#!/usr/bin/env python3
"""Envoie les lots age validés vers un stockage S3 avec une identité d’écriture seule."""

import base64
import errno
import hashlib
import json
import logging
import os
import re
import signal
import sqlite3
import stat
import sys
from contextlib import closing, contextmanager
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit

if __package__:
    from .brawliprout_backup import BackupError, Bundle, InvalidBackup, STAMP_PATTERN, TIERS, backup_lock, configured_int
else:
    from brawliprout_backup import BackupError, Bundle, InvalidBackup, STAMP_PATTERN, TIERS, backup_lock, configured_int


AGE_HEADER = b"age-encryption.org/v1\n-> "
MAX_PUT_BYTES = 5_000_000_000
CREDENTIAL_ID = "s3.json"


def https_origin(url: str) -> tuple[str, int]:
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.hostname and parsed.username is None and parsed.password is None
                and parsed.port != 0 and not parsed.fragment and not any(character.isspace() for character in url)):
            return parsed.hostname, parsed.port or 443
    except ValueError:
        pass
    raise BackupError("Une origine HTTPS valide est requise pour le stockage.", 2)


def storage_configuration(namespace: str):
    endpoint = os.environ.get(f"{namespace}_ENDPOINT", "")
    https_origin(endpoint)
    if urlsplit(endpoint).path not in ("", "/") or "?" in endpoint or "#" in endpoint:
        raise BackupError("Le point d’accès S3 doit contenir uniquement l’origine HTTPS.", 2)
    bucket = os.environ.get(f"{namespace}_BUCKET", "")
    region = os.environ.get(f"{namespace}_REGION", "")
    prefix = os.environ.get(f"{namespace}_PREFIX", "brawliprout")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket) or ".." in bucket:
        raise BackupError("Le nom du bucket est invalide.", 2)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", region):
        raise BackupError("Une région S3 explicite est requise.", 2)
    if len(prefix) > 160 or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", part) for part in prefix.split("/")):
        raise BackupError("Le préfixe S3 doit être dédié et composé de segments simples.", 2)
    ca_file = os.environ.get(f"{namespace}_CA_FILE") or None
    if ca_file:
        path = Path(ca_file)
        if not path.is_absolute() or path.resolve() != path or not path.is_file() or not protected(path.stat()):
            raise BackupError("Le fichier d’autorités TLS doit être régulier, accessible et protégé.", 2)
    return endpoint.rstrip("/"), region, bucket, prefix, ca_file


@dataclass(frozen=True)
class Settings:
    endpoint: str
    region: str
    bucket: str
    prefix: str
    source: Path
    state: Path
    ca_file: str | None
    connect_timeout: int
    read_timeout: int
    attempts: int

    @classmethod
    def from_environment(cls):
        if not configured_int("BRAWL_OFFSITE_ENABLED", 0, minimum=0, maximum=1):
            return None
        endpoint, region, bucket, prefix, ca_file = storage_configuration("BRAWL_OFFSITE")
        source = Path(os.environ.get("BRAWL_OFFSITE_SOURCE", "/run/brawliprout-encrypted"))
        state = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/brawliprout-offsite"))
        if (not source.is_absolute() or not state.is_absolute() or source in (state, *state.parents)
                or source.resolve() != source or state.resolve() != state):
            raise BackupError("Les chemins du stockage local doivent être absolus et séparés.", 2)
        return cls(
            endpoint, region, bucket, prefix, source, state, ca_file,
            configured_int("BRAWL_OFFSITE_CONNECT_TIMEOUT", 5, maximum=60),
            configured_int("BRAWL_OFFSITE_READ_TIMEOUT", 60, maximum=300),
            configured_int("BRAWL_OFFSITE_MAX_ATTEMPTS", 4, maximum=8),
        )


@contextmanager
def open_regular(path: Path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise InvalidBackup("Un fichier régulier est requis.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        if not os.path.samestat(info, os.fstat(source.fileno())):
            raise InvalidBackup("Le fichier a changé pendant sa lecture.")
        yield source, info


def protected(info: os.stat_result) -> bool:
    return os.name == "nt" or (info.st_uid in (0, os.geteuid()) and not info.st_mode & 0o022)


def private_credential(directory: Path, info: os.stat_result) -> bool:
    if os.name == "nt":
        return True
    if info.st_uid not in (0, os.geteuid()) or info.st_mode & 0o037:
        return False
    if not info.st_mode & stat.S_IRGRP:
        return True
    # L’ACL ajoutée par systemd pour l’UID de l’unité apparaît comme un droit de lecture de groupe.
    return (
        info.st_uid == info.st_gid == 0
        and directory.parent == Path("/run/credentials")
        and directory.resolve() == directory
        and bool(os.statvfs(directory).f_flag & os.ST_RDONLY)
    )


def read_identity(path: Path, *, systemd: bool = False) -> dict:
    try:
        if not path.is_absolute() or path.resolve() != path:
            raise InvalidBackup("Chemin d’identité invalide.")
        with open_regular(path) as (source, info):
            if systemd:
                private = private_credential(path.parent, info)
            else:
                private = os.name == "nt" or (info.st_uid == os.geteuid() and not info.st_mode & 0o077)
            if not private:
                raise BackupError("Les identifiants doivent être réservés à leur propriétaire.", 2)
            raw = source.read(16385)
        data = json.loads(raw) if len(raw) <= 16384 else None
    except (OSError, InvalidBackup, UnicodeError, json.JSONDecodeError):
        raise BackupError("Le fichier d’identifiants S3 est inaccessible ou invalide.", 2) from None
    if not isinstance(data, dict) or not {"access_key_id", "secret_access_key"} <= data.keys() <= {
        "access_key_id", "secret_access_key", "session_token",
    } or not all(isinstance(value, str) and re.fullmatch(r"[\x21-\x7e]+", value) for value in data.values()):
        raise BackupError("Les identifiants S3 dédiés sont incomplets ou invalides.", 2)
    return data


def credentials() -> dict:
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    if not directory or not Path(directory).is_absolute():
        raise BackupError("Le fichier d’identifiants systemd est requis.", 2)
    return read_identity(Path(directory) / CREDENTIAL_ID, systemd=True)


def create_client(settings, identity: dict, *, read_only: bool = False):
    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        raise BackupError("Installe les dépendances S3 de requirements-offsite.txt.", 2) from None

    for library in ("boto3", "botocore", "urllib3"):
        logging.getLogger(library).setLevel(logging.CRITICAL)
    client = boto3.client(
        "s3", endpoint_url=settings.endpoint, region_name=settings.region,
        aws_access_key_id=identity["access_key_id"], aws_secret_access_key=identity["secret_access_key"],
        aws_session_token=identity.get("session_token"), verify=settings.ca_file or True,
        config=Config(
            signature_version="s3v4", connect_timeout=settings.connect_timeout, read_timeout=settings.read_timeout,
            retries={"total_max_attempts": 1, "mode": "standard"}, proxies={},
            s3={"addressing_style": "path"}, request_checksum_calculation="when_required",
        ),
    )
    origin = https_origin(settings.endpoint)
    methods = {"GetObject", "ListObjectsV2", "ListObjectVersions"} if read_only else {"PutObject"}
    verb = "GET" if read_only else "PUT"

    def enforce_origin(request, event_name, **_kwargs):
        if request.method != verb or event_name.rsplit(".", 1)[-1] not in methods or https_origin(request.url) != origin:
            raise BackupError("Le SDK a tenté une opération hors de l’origine ou du périmètre S3 autorisé.", 69)

    def refuse_redirect(response, **_kwargs):
        if response and (response[0].status_code in (301, 302, 307, 308) or
                         response[1].get("Error", {}).get("Code") in ("AuthorizationHeaderMalformed", "PermanentRedirect")):
            raise BackupError("Redirection S3 refusée. Vérifie le point d’accès et la région du bucket.", 69)

    client.meta.events.register("before-send.s3", enforce_origin)
    client.meta.events.register_first("needs-retry.s3", refuse_redirect)
    return client


def s3_failure(error):
    response = error.response
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
    code = response.get("Error", {}).get("Code")
    if status == 412 or code == "PreconditionFailed":
        raise BackupError("Objet déjà présent sans reçu local. Une vérification indépendante est requise.", 76) from None
    if status == 501 or code in ("NotImplemented", "InvalidRequest", "BadDigest"):
        raise BackupError("Le stockage a refusé l’écriture conditionnelle ou son contrôle d’intégrité.", 69) from None
    if status in (408, 409, 429) or 500 <= status < 600 or code in ("SlowDown", "RequestTimeout", "Throttling"):
        return
    if status in (401, 403):
        raise BackupError("Le stockage a refusé les identifiants ou l’autorisation d’écriture.", 69) from None
    if status == 404:
        raise BackupError("Le bucket ou son point d’accès est inaccessible.", 69) from None
    raise BackupError("Le stockage a refusé l’écriture conditionnelle ou son contrôle d’intégrité.", 69) from None


def put_object(client, settings, key, stream, size, checksum):
    from botocore.exceptions import (
        ClientError, ConnectionError, HTTPClientError, SSLError,
    )

    for attempt in range(settings.attempts):
        stream.seek(0)
        try:
            result = client.put_object(
                Bucket=settings.bucket, Key=key, Body=stream, ContentLength=size, IfNoneMatch="*",
                ChecksumAlgorithm="SHA256", ChecksumSHA256=checksum,
            )
        except SSLError:
            raise BackupError("La vérification du certificat TLS a échoué.", 69) from None
        except ClientError as error:
            s3_failure(error)
        except (ConnectionError, HTTPClientError):
            pass
        else:
            if result.get("ResponseMetadata", {}).get("HTTPStatusCode") == 200 and result.get("ChecksumSHA256") == checksum:
                return
            raise BackupError("Le stockage n’a pas confirmé le SHA-256 de l’objet.", 76)
        if attempt + 1 < settings.attempts:
            sleep(min(2 ** attempt, 30))
    raise BackupError("Le transfert reste non confirmé après les tentatives réseau.", 69)


def upload(client, settings, receipts, key, stream, size, digest):
    namespace = f"{settings.endpoint}|{settings.region}|{settings.bucket}"
    if receipts.execute("SELECT 1 FROM receipts WHERE destination=? AND object_key=? AND sha256=?",
                        (namespace, key, digest.hex())).fetchone():
        return
    checksum = base64.b64encode(digest).decode("ascii")
    put_object(client, settings, key, stream, size, checksum)
    with receipts:
        receipts.execute("INSERT INTO receipts VALUES (?, ?, ?)", (namespace, key, digest.hex()))


def check_directory(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or not protected(info):
        raise InvalidBackup("Dossier d’archives inattendu ou modifiable par un tiers.")


def send_bundle(client, settings, receipts, tier, directory):
    check_directory(directory)
    bundle = Bundle.read(directory, encrypted=True)
    with open_regular(bundle.archive) as (stream, info), open_regular(bundle.checksum) as (manifest, manifest_info):
        if not protected(info) or not protected(manifest_info):
            raise InvalidBackup("Un fichier du lot est modifiable par un tiers.")
        if not len(AGE_HEADER) < info.st_size <= MAX_PUT_BYTES or stream.read(len(AGE_HEADER)) != AGE_HEADER:
            raise InvalidBackup("Le lot doit contenir une archive age de taille compatible avec un PUT unique.")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").digest()
        metadata = manifest.read(256)
        if metadata != f"{digest.hex()}  {bundle.archive.name}\n".encode("ascii"):
            raise InvalidBackup("Le SHA-256 local de l’archive ne correspond pas.")

        prefix = f"{settings.prefix}/{tier}/{directory.name}/{digest.hex()}"
        upload(client, settings, receipts, f"{prefix}/{bundle.archive.name}", stream, info.st_size, digest)
        upload(client, settings, receipts, f"{prefix}/{bundle.checksum.name}", BytesIO(metadata), len(metadata),
               hashlib.sha256(metadata).digest())


def send_pending(settings: Settings, client) -> int:
    with backup_lock(settings.state), closing(sqlite3.connect(settings.state / "receipts.sqlite3")) as receipts:
        receipts.execute("""
            CREATE TABLE IF NOT EXISTS receipts (
                destination TEXT, object_key TEXT, sha256 TEXT,
                PRIMARY KEY (destination, object_key)
            )
        """)
        if not os.path.lexists(settings.source):
            print("Externalisation active. Aucun lot chiffré local disponible.")
            return 0
        check_directory(settings.source)
        confirmed = failed = code = 0
        for tier in TIERS:
            folder = settings.source / tier
            if not os.path.lexists(folder):
                continue
            try:
                check_directory(folder)
            except InvalidBackup as error:
                print(f"{tier} · refusé · {error}", file=sys.stderr)
                failed += 1
                code = max(code, 65)
                continue
            for directory in sorted(folder.iterdir()):
                # Un lot expiré peut disparaître entre le parcours et l’ouverture.
                try:
                    send_bundle(client, settings, receipts, tier, directory)
                except FileNotFoundError:
                    continue
                except (BackupError, InvalidBackup) as error:
                    name = directory.name if STAMP_PATTERN.fullmatch(directory.name) else "nom inattendu"
                    print(f"{tier}/{name} · lot non confirmé · {error}", file=sys.stderr)
                    failed += 1
                    code = max(code, error.code if isinstance(error, BackupError) else 65)
                else:
                    confirmed += 1
        print(f"Externalisation S3 · {confirmed} lots confirmés · {failed} lots en échec.")
        return code


def main() -> int:
    os.umask(0o077)
    try:
        settings = Settings.from_environment()
        if settings is None:
            print("Externalisation S3 désactivée.")
            return 0
        with closing(create_client(settings, credentials())) as client:
            return send_pending(settings, client)
    except BackupError as error:
        print(str(error), file=sys.stderr)
        return error.code
    except InvalidBackup as error:
        print(str(error), file=sys.stderr)
        return 65
    except KeyboardInterrupt:
        print("Externalisation interrompue. Les lots locaux sont conservés.", file=sys.stderr)
        return 130
    except (OSError, sqlite3.Error) as error:
        print("Lecture des lots ou écriture des reçus impossible.", file=sys.stderr)
        return 73 if getattr(error, "errno", None) == errno.ENOSPC else 1
    except Exception:
        # Les erreurs inattendues du SDK peuvent contenir des URLs signées ou des en-têtes.
        print("L’initialisation ou l’envoi S3 a échoué.", file=sys.stderr)
        return 69


def stop(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    raise SystemExit(main())
