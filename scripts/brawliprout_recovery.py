"""Liste et télécharge des lots age S3 depuis une machine de confiance."""

import argparse
import errno
import hashlib
import os
import re
import signal
import sys
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from botocore.exceptions import BotoCoreError, ClientError, SSLError

from scripts.brawliprout_backup import (
    BLOCK_SIZE, STAMP, STAMP_PATTERN, TIERS, BackupError, InvalidBackup, backup_lock, configured_int,
    private_file, require_space, stop, sync_directory,
)
from scripts.brawliprout_offsite import AGE_HEADER, MAX_PUT_BYTES, create_client, read_identity, storage_configuration


SHA256 = re.compile(r"[a-f0-9]{64}")
MANIFEST_LIMIT = 256
LIST_LIMIT = 20


@dataclass(frozen=True)
class RecoverySettings:
    endpoint: str
    region: str
    bucket: str
    prefix: str
    ca_file: str | None
    connect_timeout: int = 5
    read_timeout: int = 30
    deadline_seconds: int = 900
    archive_limit: int = 4096 * BLOCK_SIZE
    reserve: int = 64 * BLOCK_SIZE

    @classmethod
    def from_environment(cls):
        return cls(
            *storage_configuration("BRAWL_RECOVERY"),
            configured_int("BRAWL_RECOVERY_CONNECT_TIMEOUT", 5, maximum=60),
            configured_int("BRAWL_RECOVERY_READ_TIMEOUT", 30, maximum=300),
            configured_int("BRAWL_RECOVERY_TIMEOUT_SECONDS", 900, maximum=7200),
            configured_int("BRAWL_RECOVERY_MAX_MIB", 4096, maximum=MAX_PUT_BYTES // BLOCK_SIZE) * BLOCK_SIZE,
            configured_int("BRAWL_RECOVERY_MIN_FREE_MIB", 64) * BLOCK_SIZE,
        )


@dataclass(frozen=True)
class Lot:
    tier: str
    stamp: str
    sha256: str

    @classmethod
    def parse(cls, identifier):
        parts = identifier.split("/")
        if (len(parts) != 3 or parts[0] not in TIERS or not STAMP_PATTERN.fullmatch(parts[1])
                or not SHA256.fullmatch(parts[2])):
            raise InvalidBackup("Identifiant du lot S3 invalide.")
        try:
            datetime.strptime(parts[1], STAMP)
        except ValueError:
            raise InvalidBackup("L’horodatage du lot S3 est invalide.") from None
        return cls(*parts)

    @property
    def identifier(self):
        return f"{self.tier}/{self.stamp}/{self.sha256}"

    @property
    def archive_name(self):
        return f"{self.stamp}.sqlite3.gz.age"

    @property
    def manifest_name(self):
        return self.archive_name + ".sha256"

    def object_key(self, prefix, name):
        return f"{prefix}/{self.identifier}/{name}"


@dataclass(frozen=True)
class RemoteFile:
    name: str
    size: int
    modified: datetime | None
    version: str | None
    latest: bool


def version_id(value):
    # Les IDs S3 sont opaques. Aucun caractère de contrôle ne doit atteindre le terminal.
    if not isinstance(value, str) or not re.fullmatch(r"[\x21-\x7e]{1,1024}", value):
        raise InvalidBackup("Identifiant de version S3 invalide.")
    return value


@contextmanager
def storage_errors():
    try:
        yield
    except SSLError:
        raise BackupError("La vérification du certificat TLS a échoué.", 69) from None
    except ClientError as error:
        response = error.response.get("ResponseMetadata", {})
        if response.get("HTTPStatusCode") in (401, 403):
            raise BackupError("Le stockage refuse l’identité de lecture ou ses permissions.", 69) from None
        if response.get("HTTPStatusCode") == 404:
            raise InvalidBackup("Le bucket, un objet ou une version demandée est absent.") from None
        raise BackupError("Le stockage n’a pas pu servir la demande de reprise.", 69) from None
    except BotoCoreError:
        raise BackupError("Réponse S3 incomplète ou stockage indisponible.", 69) from None


def remote_lots(client, settings, *, versions=False, tier=None):
    operation = "list_object_versions" if versions else "list_objects_v2"
    prefix = f"{settings.prefix}/"
    search_prefix = f"{prefix}{tier}/" if tier else prefix
    lots = {}
    with storage_errors():
        pages = client.get_paginator(operation).paginate(Bucket=settings.bucket, Prefix=search_prefix)
        for number, page in enumerate(pages, 1):
            if number > LIST_LIMIT:
                raise BackupError("Inventaire S3 trop long. Indique une catégorie avec --tier.", 69)
            for entry in page.get("Versions" if versions else "Contents", ()):
                key = entry.get("Key", "")
                if not key.startswith(search_prefix):
                    continue
                identifier, _, name = key[len(prefix):].rpartition("/")
                try:
                    lot = Lot.parse(identifier)
                    version = version_id(entry.get("VersionId")) if versions else None
                except InvalidBackup:
                    continue
                if name in (lot.archive_name, lot.manifest_name):
                    lots.setdefault(lot, []).append(RemoteFile(
                        name, entry["Size"], entry.get("LastModified"), version, entry.get("IsLatest", True),
                    ))
            if number == LIST_LIMIT and page.get("IsTruncated"):
                raise BackupError("Inventaire S3 trop long. Indique une catégorie avec --tier.", 69)
    return sorted(lots.items(), key=lambda item: (item[0].stamp, item[0].tier), reverse=True)


def display_lots(lots):
    if not lots:
        print("Aucun lot Brawliprout trouvé dans ce préfixe.")
    for lot, files in lots:
        expected = {lot.archive_name, lot.manifest_name}
        available = {file.name for file in files}
        current = {file.name for file in files if file.latest}
        if current == expected:
            state = "complet"
        elif available == expected:
            state = "versions historiques présentes · lot courant incomplet"
        else:
            state = "incomplet"
        print(f"{lot.identifier} · {state}")
        for file in files:
            date = f" · {file.modified.isoformat()}" if file.modified else ""
            version = f" · version {file.version}{' (courante)' if file.latest else ''}" if file.version else ""
            print(f"  {file.name} · {file.size} octets{date}{version}")


def get_file(client, settings, lot, name, version, destination, max_bytes, deadline, *, reserve=0):
    params = {"Bucket": settings.bucket, "Key": lot.object_key(settings.prefix, name)}
    if version is not None:
        params["VersionId"] = version_id(version)
    if monotonic() >= deadline:
        raise BackupError("Délai total de téléchargement dépassé.", 69)
    with storage_errors():
        response = client.get_object(**params)
        with closing(response["Body"]) as body:
            size = response.get("ContentLength")
            if type(size) is not int or not 0 < size <= max_bytes:
                raise InvalidBackup("La taille annoncée pour un objet est absente ou dépasse la limite.")
            if version is not None and response.get("VersionId") != version:
                raise InvalidBackup("Le stockage n’a pas servi la version S3 demandée.")
            require_space(destination.parent, size + reserve)
            read = getattr(body, "read1", body.read)
            digest = hashlib.sha256()
            received = 0
            with private_file(destination) as output:
                while True:
                    if monotonic() >= deadline:
                        raise BackupError("Délai total de téléchargement dépassé.", 69)
                    chunk = read(min(BLOCK_SIZE, size - received + 1))
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > size:
                        raise InvalidBackup("La taille téléchargée dépasse la taille annoncée.")
                    digest.update(chunk)
                    output.write(chunk)
                if received != size:
                    raise InvalidBackup("Le téléchargement de l’objet est incomplet.")
                output.flush()
                os.fsync(output.fileno())
    return digest.hexdigest()


def download_lot(client, settings, lot, output, *, archive_version=None, manifest_version=None, expected_sha256=None):
    if (archive_version is None) != (manifest_version is None):
        raise InvalidBackup("Indique les versions de l’archive et du manifeste ensemble.")
    if expected_sha256 is not None and expected_sha256 != lot.sha256:
        raise InvalidBackup("Le lot ne correspond pas à l’empreinte indépendante fournie.")
    if output.absolute() != output.resolve():
        raise InvalidBackup("Le dossier de téléchargement contient un lien ou un chemin inattendu.")
    deadline = monotonic() + settings.deadline_seconds
    with backup_lock(output), TemporaryDirectory(prefix=".pending-download-", dir=output) as temp:
        destination = output / lot.stamp
        if os.path.lexists(destination):
            raise InvalidBackup("Un lot existe déjà dans le répertoire de téléchargement.")
        stage = Path(temp) / lot.stamp
        stage.mkdir(mode=0o700)
        manifest = stage / lot.manifest_name
        archive = stage / lot.archive_name
        get_file(client, settings, lot, manifest.name, manifest_version, manifest, MANIFEST_LIMIT, deadline)
        if manifest.read_bytes() != f"{lot.sha256}  {archive.name}\n".encode("ascii"):
            raise InvalidBackup("Le manifeste ne correspond pas au nom et au SHA-256 du lot distant.")
        digest = get_file(client, settings, lot, archive.name, archive_version, archive,
                          settings.archive_limit, deadline, reserve=settings.reserve)
        with archive.open("rb") as stream:
            if (archive.stat().st_size <= len(AGE_HEADER) or digest != lot.sha256
                    or stream.read(len(AGE_HEADER)) != AGE_HEADER):
                raise InvalidBackup("Le contenu age ou le SHA-256 de l’archive est invalide.")
        if os.path.lexists(destination):
            raise InvalidBackup("Un lot existe déjà dans le répertoire de téléchargement.")
        sync_directory(stage)
        stage.rename(destination)
        sync_directory(output)
    return destination / lot.archive_name


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", type=Path, required=True, help="Fichier JSON privé de l’identité S3 de lecture.")
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="Affiche les lots reconnus et indique les lots incomplets.")
    listing.add_argument("--versions", action="store_true", help="Affiche les versions conservées par le fournisseur.")
    listing.add_argument("--tier", choices=TIERS)
    download = actions.add_parser("download", help="Télécharge exactement le lot indiqué.")
    download.add_argument("lot", help="Identifiant catégorie/horodatage/SHA-256 fourni par list.")
    download.add_argument("--output", type=Path, required=True)
    download.add_argument("--archive-version")
    download.add_argument("--manifest-version")
    download.add_argument("--expected-sha256", help="Empreinte obtenue d’une source indépendante, si disponible.")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        settings = RecoverySettings.from_environment()
        with closing(create_client(settings, read_identity(args.credentials.absolute()), read_only=True)) as client:
            if args.action == "list":
                display_lots(remote_lots(client, settings, versions=args.versions, tier=args.tier))
            else:
                archive = download_lot(client, settings, Lot.parse(args.lot), args.output,
                                       archive_version=args.archive_version, manifest_version=args.manifest_version,
                                       expected_sha256=args.expected_sha256)
                print(f"Lot téléchargé, format et SHA-256 vérifiés · {archive}")
                print("Vérifie la provenance du lot avant le déchiffrement et la restauration.")
    except BackupError as error:
        print(str(error), file=sys.stderr)
        return error.code
    except InvalidBackup as error:
        print(str(error), file=sys.stderr)
        return 65
    except OSError as error:
        if error.errno == errno.ENOSPC:
            print("Espace disque insuffisant pour le téléchargement.", file=sys.stderr)
            return 73
        print("Accès au disque ou publication du téléchargement en échec.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Téléchargement interrompu.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    raise SystemExit(main())
