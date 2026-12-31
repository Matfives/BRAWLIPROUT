#!/usr/bin/env python3
"""Sauvegardes vérifiées du volume Brawliprout et restauration isolée."""

import argparse
import errno
import gzip
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import zlib
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.sqlite_backup import InvalidBackup, prepare_restored_database, verify_database, verify_rotations

TIERS = ("daily", "weekly", "pre-deploy")
STAMP = "brawliprout-%Y-%m-%d_%H-%M-%S.%fZ"
STAMP_PATTERN = re.compile(r"brawliprout-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.\d{6}Z", re.ASCII)
SQLITE_NAME = "battles.sqlite3"
APP_USER = "10001:10001"
BLOCK_SIZE = 1024 * 1024
CONFIRM_QUARANTINE = "QUARANTAINE"
AGE_RECIPIENT = re.compile(r"(?:age1|age1pq1)[02-9a-z]+", re.ASCII)


class BackupError(Exception):
    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def configured_int(name: str, default: int, *, minimum: int = 1, maximum: int | None = None) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
        if value >= minimum and (maximum is None or value <= maximum):
            return value
    except ValueError:
        pass
    raise BackupError(f"Valeur invalide pour {name}.", 2)


def configured_recipient() -> str | None:
    if configured_int("BRAWL_BACKUP_AGE_ENABLED", 0, minimum=0, maximum=1):
        return os.environ.get("BRAWL_BACKUP_AGE_RECIPIENT", "")
    return None


def configured_reader_gid() -> int | None:
    group = os.environ.get("BRAWL_BACKUP_AGE_READER_GROUP")
    if not group:
        return None
    try:
        import grp

        gid = grp.getgrnam(group).gr_gid
        if gid != 0:
            return gid
    except (ImportError, KeyError):
        pass
    raise BackupError("Le groupe dédié à la lecture des lots chiffrés est invalide.", 2)


@dataclass(frozen=True)
class Retention:
    daily_days: int = 7
    weekly_weeks: int = 4
    pre_deploy_days: int = 14
    weekly_day: int = 6
    min_free_bytes: int = 256 * BLOCK_SIZE

    @classmethod
    def from_environment(cls):
        return cls(
            configured_int("BRAWL_BACKUP_DAILY_DAYS", 7),
            configured_int("BRAWL_BACKUP_WEEKLY_WEEKS", 4),
            configured_int("BRAWL_BACKUP_PRE_DEPLOY_DAYS", 14),
            configured_int("BRAWL_BACKUP_WEEKLY_DAY", 6, minimum=0, maximum=6),
            configured_int("BRAWL_BACKUP_MIN_FREE_MIB", 256) * BLOCK_SIZE,
        )


def private_directory(path: Path, *, create: bool = True) -> None:
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or (
        os.name != "nt" and (info.st_uid != os.geteuid() or info.st_mode & 0o077)
    ):
        raise BackupError("Le répertoire de sauvegarde doit appartenir à l’opérateur avec les droits 0700.", 2)


@contextmanager
def backup_lock(root: Path):
    private_directory(root)
    lock_path = root / ".backup.lock"
    if lock_path.is_symlink():
        raise BackupError("Le verrou de sauvegarde est invalide.", 2)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(descriptor, "rb+") as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise BackupError("Le verrou de sauvegarde est invalide.", 2)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise BackupError("Une sauvegarde ou une restauration est déjà en cours.", 75) from None
            raise
        yield


def sync_directory(path: Path) -> None:
    if os.name != "nt":
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def require_space(path: Path, size: int) -> None:
    if shutil.disk_usage(path).free < size:
        raise BackupError("Espace disque insuffisant dans le répertoire de sauvegarde.", 73)


def private_file(path: Path):
    return os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600), "wb")


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@dataclass(frozen=True)
class Bundle:
    directory: Path
    date: datetime
    encrypted: bool = False

    @property
    def archive(self) -> Path:
        suffix = ".sqlite3.gz.age" if self.encrypted else ".sqlite3.gz"
        return self.directory / (self.directory.name + suffix)

    @property
    def checksum(self) -> Path:
        return self.archive.with_name(self.archive.name + ".sha256")

    @classmethod
    def read(cls, directory: Path, *, encrypted: bool = False):
        """Ne reconnaît que les lots complets émis par cet outil."""
        if not STAMP_PATTERN.fullmatch(directory.name) or directory.is_symlink() or not directory.is_dir():
            raise InvalidBackup("Nom ou dossier de sauvegarde invalide.")
        try:
            date = datetime.strptime(directory.name, STAMP).replace(tzinfo=timezone.utc)
        except ValueError:
            raise InvalidBackup("Horodatage de sauvegarde invalide.") from None
        bundle = cls(directory, date, encrypted)
        if set(directory.iterdir()) != {bundle.archive, bundle.checksum} or any(
            not stat.S_ISREG(path.lstat().st_mode) for path in (bundle.archive, bundle.checksum)
        ):
            raise InvalidBackup("Le lot de sauvegarde est incomplet ou contient des fichiers inattendus.")
        bundle.expected_digest()
        return bundle

    def expected_digest(self) -> str:
        with self.checksum.open("rb") as source:
            metadata = source.read(256)
        expected = re.fullmatch(rb"([0-9a-f]{64})  " + re.escape(self.archive.name.encode("ascii")) + rb"\n", metadata)
        if expected is None:
            raise InvalidBackup("Le fichier SHA-256 est invalide.")
        return expected[1].decode("ascii")

    def verify_digest(self) -> None:
        if digest(self.archive) != self.expected_digest():
            raise InvalidBackup("L’empreinte SHA-256 de la sauvegarde ne correspond pas.")


def write_checksum(bundle: Bundle) -> None:
    with private_file(bundle.checksum) as checksum:
        checksum.write(f"{digest(bundle.archive)}  {bundle.archive.name}\n".encode("ascii"))
        checksum.flush()
        os.fsync(checksum.fileno())
    bundle.verify_digest()
    sync_directory(bundle.directory)


ROTATIONS = "rotations.sqlite3"
MAGIC = b"BSTracker/2\n"


def manifest(paths):
    return {"format": 2, "files": [
        {"name": file.name, "version": version, "size": file.stat().st_size, "sha256": digest(file)}
        for file, version in zip(paths, (0, 1), strict=True)
    ]}


def read_pair(data, destination, budget):
    # Noms et ordre imposés localement. Aucune extraction de chemin fourni.
    try:
        meta = json.loads(data.readline(4096))
        files = meta["files"]
        if meta["format"] != 2 or not isinstance(files, list) or len(files) != 2:
            raise ValueError
        for item, name, version in zip(files, (SQLITE_NAME, ROTATIONS), (0, 1)):
            size = item["size"]
            if (item["name"] != name or item["version"] != version
                    or type(size) is not int or size <= 0):
                raise ValueError
            budget -= size
            if budget < 0:
                raise BackupError("Espace disque insuffisant pour les deux bases.", 73)
            checksum = hashlib.sha256()
            with (private_file(destination.with_name(name)) if destination else nullcontext()) as output:
                while size:
                    chunk = data.read(min(BLOCK_SIZE, size))
                    if not chunk:
                        raise ValueError
                    checksum.update(chunk)
                    if output:
                        output.write(chunk)
                    size -= len(chunk)
            if checksum.hexdigest() != item["sha256"]:
                raise ValueError
        if data.read(1):
            raise ValueError
        return meta
    except (ValueError, KeyError, TypeError, RecursionError):
        raise InvalidBackup("Manifeste ou contenu du lot incompatible.") from None


def compress_snapshot(snapshot: Path, directory: Path, now: datetime) -> Bundle:
    bundle = Bundle(directory, now)
    directory.mkdir(mode=0o700)
    other = snapshot.with_name(ROTATIONS)
    paths = (snapshot, other)
    header = manifest(paths) if other.is_file() else None
    original_digest = None if header else digest(snapshot)
    with snapshot.open("rb") as source, private_file(bundle.archive) as target:
        with gzip.GzipFile(filename="", fileobj=target, mode="wb", compresslevel=6, mtime=0) as compressed:
            if header:
                compressed.write(MAGIC + json.dumps(header).encode("ascii") + b"\n")
            shutil.copyfileobj(source, compressed, length=BLOCK_SIZE)
            if header:
                with other.open("rb") as second:
                    shutil.copyfileobj(second, compressed, length=BLOCK_SIZE)
        target.flush()
        os.fsync(target.fileno())
    with gzip.open(bundle.archive, "rb") as restored:
        if header:
            if restored.read(len(MAGIC)) != MAGIC or read_pair(restored, None, sum(
                    item["size"] for item in header["files"])) != header:
                raise InvalidBackup("Échec du contrôle du lot double.")
        elif hashlib.file_digest(restored, "sha256").hexdigest() != original_digest:
            raise InvalidBackup("Le flux gzip ne correspond pas à l’instantané SQLite.")
    write_checksum(bundle)
    return bundle


def recognized_bundles(tier: Path, *, encrypted: bool = False):
    for directory in tier.iterdir():
        try:
            yield Bundle.read(directory, encrypted=encrypted)
        except InvalidBackup:
            continue


def weekly_needed(tier: Path, plan: Retention, now: datetime) -> bool:
    paris = ZoneInfo("Europe/Paris")
    today = now.astimezone(paris).date()
    due = today - timedelta(days=(today.weekday() - plan.weekly_day) % 7)
    for bundle in recognized_bundles(tier):
        if due <= bundle.date.astimezone(paris).date() <= today:
            try:
                bundle.verify_digest()
            except InvalidBackup:
                continue
            return False
    return True


def prune(root: Path, plan: Retention, now: datetime, kept: set[Path], *, encrypted: bool = False) -> None:
    # Appelé seulement après la publication et la synchronisation d’au moins
    # un nouveau lot vérifié. Chaque fichier supprimé appartient à un lot reconnu.
    for tier, age in zip(TIERS, (timedelta(days=plan.daily_days), timedelta(weeks=plan.weekly_weeks),
                                timedelta(days=plan.pre_deploy_days)), strict=True):
        for bundle in recognized_bundles(root / tier, encrypted=encrypted):
            if bundle.directory in kept or bundle.date > now - age:
                continue
            try:
                bundle.verify_digest()
            except InvalidBackup:
                continue
            # Retire le lot complet de l’arborescence publiée avant de supprimer ses fichiers.
            with TemporaryDirectory(prefix=".pending-expire-", dir=root.parent if encrypted else root) as work:
                bundle.directory.rename(Path(work) / bundle.directory.name)
                sync_directory(root / tier)


def link_bundle(bundle: Bundle, directory: Path) -> Path:
    directory.mkdir(mode=0o700, parents=True)
    for file in (bundle.archive, bundle.checksum):
        (directory / file.name).hardlink_to(file)
    sync_directory(directory)
    return directory


def publish_bundles(root: Path, tiers: list[str], pending: list[Path]) -> list[Path]:
    published = []
    for tier, directory in zip(tiers, pending, strict=True):
        target = root / tier / directory.name
        directory.rename(target)
        sync_directory(target.parent)
        published.append(target)
    return published


def run_age(source: Path, destination: Path, args: list[str], *, timeout: int, failure: str) -> None:
    tool = shutil.which("age")
    if tool is None:
        raise BackupError("L’exécutable officiel age est introuvable.", 69)
    with source.open("rb") as data, private_file(destination) as output:
        try:
            subprocess.run([tool, *args], stdin=data, stdout=output, stderr=subprocess.DEVNULL,
                           check=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise BackupError("Le traitement age a dépassé le délai imparti.", 69) from None
        except subprocess.CalledProcessError:
            raise BackupError(failure, 65) from None
        except OSError:
            raise BackupError("Impossible de lancer age.", 69) from None
        output.flush()
        if os.fstat(output.fileno()).st_size == 0:
            raise InvalidBackup("age a produit un fichier vide.")
        os.fsync(output.fileno())


def encrypted_directory(path: Path, reader_gid: int | None) -> None:
    if os.name == "nt":
        private_directory(path)
        return
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o027:
        raise BackupError("Le dossier des lots chiffrés est insuffisamment protégé.", 2)
    if reader_gid is not None and info.st_gid != reader_gid:
        os.chown(path, -1, reader_gid, follow_symlinks=False)
    mode = 0o750 if reader_gid is not None else 0o700
    if stat.S_IMODE(info.st_mode) != mode:
        path.chmod(mode)


def share_bundle(bundle: Bundle, reader_gid: int) -> None:
    if all((path.stat().st_gid, stat.S_IMODE(path.stat().st_mode)) == (reader_gid, mode)
           for path, mode in ((bundle.directory, 0o750), (bundle.archive, 0o640), (bundle.checksum, 0o640))):
        return
    bundle.verify_digest()
    for path in (bundle.archive, bundle.checksum):
        os.chown(path, -1, reader_gid, follow_symlinks=False)
        path.chmod(0o640)
    encrypted_directory(bundle.directory, reader_gid)


def publish_encrypted(root: Path, bundle: Bundle, tiers: list[str], work: Path, recipient: str,
                      *, reserve: int, timeout: int, reader_gid: int | None = None) -> list[Path]:
    if not AGE_RECIPIENT.fullmatch(recipient):
        raise BackupError("Indique une clé publique age native dans BRAWL_BACKUP_AGE_RECIPIENT.", 2)
    bundle.verify_digest()
    encrypted_root = root / "encrypted"
    encrypted_directory(encrypted_root, reader_gid)
    name = bundle.directory.name
    for tier in TIERS:
        directory = encrypted_root / tier
        encrypted_directory(directory, reader_gid)
        if reader_gid is not None:
            for existing in recognized_bundles(directory, encrypted=True):
                try:
                    share_bundle(existing, reader_gid)
                except InvalidBackup:
                    continue
    if any(os.path.lexists(encrypted_root / tier / name) for tier in tiers):
        raise BackupError("Ce lot chiffré existe déjà.")

    size = bundle.archive.stat().st_size
    require_space(root, size + size // 1000 + BLOCK_SIZE + reserve)
    encrypted = Bundle(work / "age" / name, bundle.date, encrypted=True)
    encrypted.directory.mkdir(mode=0o700, parents=True)
    run_age(bundle.archive, encrypted.archive, ["--encrypt", "--recipient", recipient], timeout=timeout,
            failure="Chiffrement age refusé. Vérifie la clé publique et la version de age.")
    write_checksum(encrypted)

    pending = [encrypted.directory]
    if len(tiers) == 2:
        pending.append(link_bundle(encrypted, work / "age-weekly" / name))
    if reader_gid is not None:
        for directory in pending:
            share_bundle(Bundle(directory, bundle.date, encrypted=True), reader_gid)
    return publish_bundles(encrypted_root, tiers, pending)


def create_backup(root: Path, kind: str, plan: Retention, source, *, now: datetime | None = None,
                  age_recipient: str | None = None, age_timeout: int = 900, reader_gid: int | None = None) -> list[Path]:
    if kind not in ("scheduled", *TIERS):
        raise BackupError("Type de sauvegarde invalide.", 2)
    with backup_lock(root):
        for tier in TIERS:
            private_directory(root / tier)
        stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        tiers = ["daily" if kind == "scheduled" else kind]
        if kind == "scheduled" and weekly_needed(root / "weekly", plan, stamp):
            tiers.append("weekly")
        size = source.measure()
        require_space(root, 2 * size + size // 1000 + BLOCK_SIZE + plan.min_free_bytes)
        name = stamp.strftime(STAMP)
        for tier in tiers:
            if os.path.lexists(root / tier / name):
                raise BackupError("Un lot de sauvegarde porte déjà cet horodatage.")

        with TemporaryDirectory(prefix=".pending-", dir=root) as work:
            workspace = Path(work)
            source_dir = workspace / "sqlite"
            source_dir.mkdir(mode=0o700)
            snapshot = source_dir / SQLITE_NAME
            source.snapshot(snapshot)
            verify_database(snapshot)
            other = source_dir / ROTATIONS
            if hasattr(source, "snapshot_rotations"):
                try:
                    copied = source.snapshot_rotations(other)
                    if not copied and configured_int("BRAWL_BACKUP_REQUIRE_ROTATIONS", 0, minimum=0, maximum=1):
                        raise BackupError("Historique requis absent.", 65)
                    if copied:
                        verify_rotations(other)
                        if age_recipient is None:
                            raise BackupError("Le lot double exige age.", 2)
                except (BackupError, InvalidBackup, OSError, sqlite3.Error):
                    # Aucun lot partiel dans les niveaux soumis à rétention ou export.
                    other.unlink(missing_ok=True)
                    rescue = root / "partial"
                    private_directory(rescue)
                    fallback = compress_snapshot(snapshot, workspace / name, stamp)
                    publish_bundles(rescue, ["."], [fallback.directory])
                    if age_recipient:
                        publish_encrypted(rescue, Bundle(rescue / name, stamp), ["daily"], workspace,
                                          age_recipient, reserve=plan.min_free_bytes,
                                          timeout=age_timeout, reader_gid=None)
                    raise BackupError("Rotations en échec. Copie joueurs isolée dans partial. Lot incomplet.", 65) from None
            size = snapshot.stat().st_size + (other.stat().st_size if other.exists() else 0)
            require_space(root, size + size // 1000 + BLOCK_SIZE + plan.min_free_bytes)
            bundle = compress_snapshot(snapshot, workspace / name, stamp)
            pending = [bundle.directory]
            if len(tiers) == 2:
                pending.append(link_bundle(bundle, workspace / "copy" / name))

            published = publish_bundles(root, tiers, pending)
            if age_recipient is not None:
                encrypted = publish_encrypted(
                    root, Bundle(published[0], stamp), tiers, workspace, age_recipient,
                    reserve=plan.min_free_bytes, timeout=age_timeout, reader_gid=reader_gid,
                )
                prune(root / "encrypted", plan, stamp, set(encrypted), encrypted=True)
        prune(root, plan, stamp, set(published))
        return [Bundle(directory, stamp).archive for directory in published]


def unpack_verified(archive: Path, destination: Path, reserve: int) -> None:
    private_directory(archive.parent, create=False)
    bundle = Bundle.read(archive.parent)
    if bundle.archive != archive:
        raise InvalidBackup("Indique le fichier .sqlite3.gz du lot de sauvegarde.")
    bundle.verify_digest()
    unpack_gzip(archive, destination, reserve)


def unpack_gzip(archive: Path, destination: Path, reserve: int) -> None:
    budget = shutil.disk_usage(destination.parent).free - reserve
    if budget <= 0:
        raise BackupError("Espace disque insuffisant pour la restauration.", 73)
    try:
        with gzip.open(archive, "rb") as data:
            if data.peek(len(MAGIC)).startswith(MAGIC):
                data.read(len(MAGIC))
                if destination.name != SQLITE_NAME:
                    raise InvalidBackup("La restauration double exige battles.sqlite3.")
                read_pair(data, destination, budget)
                verify_rotations(destination.with_name(ROTATIONS))
                return
            with private_file(destination) as output:
                while chunk := data.read(BLOCK_SIZE):
                    budget -= len(chunk)
                    if budget < 0:
                        raise BackupError("Espace disque insuffisant pour la restauration.", 73)
                    output.write(chunk)
    except (gzip.BadGzipFile, EOFError, zlib.error):
        raise InvalidBackup("Le fichier gzip est corrompu.") from None


def encrypt_backup(root: Path, archive: Path, recipient: str, *, reserve: int, timeout: int,
                   reader_gid: int | None = None) -> Path:
    root = root.absolute()
    archive = archive.absolute()
    tier = archive.parent.parent
    if tier.parent != root or tier.name not in TIERS:
        raise InvalidBackup("Choisis un lot local dans daily, weekly ou pre-deploy du répertoire de sauvegarde.")
    with backup_lock(root), TemporaryDirectory(prefix=".pending-encrypt-", dir=root) as work:
        private_directory(tier, create=False)
        work = Path(work)
        snapshot = work / SQLITE_NAME
        unpack_verified(archive, snapshot, reserve)
        verify_database(snapshot)
        snapshot.unlink()
        bundle = Bundle.read(archive.parent)
        [directory] = publish_encrypted(root, bundle, [tier.name], work, recipient, reserve=reserve, timeout=timeout,
                                        reader_gid=reader_gid)
        return Bundle(directory, bundle.date, encrypted=True).archive


def recover_backup(archive: Path, identity: Path, output_root: Path, *, reserve: int, timeout: int,
                   timings: dict[str, float] | None = None) -> Path:
    archive = archive.absolute()
    private_directory(archive.parent, create=False)
    encrypted = Bundle.read(archive.parent, encrypted=True)
    if archive != encrypted.archive:
        raise InvalidBackup("Indique le fichier .sqlite3.gz.age du lot chiffré.")
    encrypted.verify_digest()
    if not identity.is_file():
        raise BackupError("Le fichier d’identité age est introuvable.", 2)

    with backup_lock(output_root), TemporaryDirectory(prefix=".pending-recovery-", dir=output_root) as work:
        workspace = Path(work)
        name = encrypted.directory.name
        destination = output_root / name
        if os.path.lexists(destination):
            raise BackupError("Un lot existe déjà dans le répertoire de récupération.")

        require_space(output_root, encrypted.archive.stat().st_size + reserve)
        compressed = workspace / "decrypted.sqlite3.gz"
        start = monotonic()
        run_age(encrypted.archive, compressed, ["--decrypt", "--identity", str(identity.absolute())],
                timeout=timeout, failure="Déchiffrement age refusé. Vérifie l’identité et l’intégrité du fichier.")
        if timings is not None:
            timings["dechiffrement"] = monotonic() - start
        snapshot = workspace / SQLITE_NAME
        unpack_gzip(compressed, snapshot, reserve)
        compressed.unlink()
        start = monotonic()
        prepare_restored_database(snapshot, quarantine=True)
        if timings is not None:
            timings["controles_sqlite_et_quarantaine"] = monotonic() - start
        rotation = snapshot.with_name(ROTATIONS)
        size = snapshot.stat().st_size + (rotation.stat().st_size if rotation.exists() else 0)
        require_space(output_root, size + size // 1000 + BLOCK_SIZE + reserve)
        quarantined = compress_snapshot(snapshot, workspace / name, encrypted.date)
        quarantined.directory.rename(destination)
        sync_directory(output_root)
        return Bundle(destination, encrypted.date).archive


def restore_backup(root: Path, archive: Path, engine, *, min_free_bytes: int, quarantine: bool = False) -> str:
    with backup_lock(root), TemporaryDirectory(prefix=".pending-restore-", dir=root) as work:
        destination = Path(work) / SQLITE_NAME
        unpack_verified(archive.absolute(), destination, min_free_bytes)
        prepare_restored_database(destination, quarantine=quarantine)
        return engine.restore(destination, quarantine=quarantine, min_free_bytes=min_free_bytes)


# Les conteneurs auxiliaires n’héritent ni de Compose, ni du .env de l’application.
MEASURE_SQLITE = """
from pathlib import Path
db = Path('/data/battles.sqlite3')
size = db.stat().st_size
if not db.is_file() or size <= 0:
    raise SystemExit(1)
wal = db.with_suffix('.sqlite3-wal')
try:
    size += wal.stat().st_size
except FileNotFoundError:
    pass
print(size)
"""
COPY_ROTATIONS = """
import os
import sqlite3
from pathlib import Path
from contextlib import closing
from app.sqlite_backup import backup_database

path = Path('/data/rotations.sqlite3')
dest = Path('/snapshot/rotations.sqlite3')
if not os.path.lexists(path):
    print('absent')
    raise SystemExit
if path.is_symlink() or not path.is_file() or not path.stat().st_size:
    raise SystemExit(1)
wal = Path(str(path)+'-wal')
# Un volume en lecture seule ne permet pas à SQLite de recréer le SHM
# après la fermeture du dernier écrivain. Refuser toute activité concurrente
# dans cette variante sans WAL.
if os.path.lexists(wal):
    backup_database(path, dest)
else:
    def signature():
        info = path.stat()
        return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    before = signature()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True)) as src:
        with closing(sqlite3.connect(dest)) as out:
            src.backup(out, pages=256)
            out.execute('PRAGMA journal_mode=DELETE')
    if before != signature() or os.path.lexists(wal):
        raise SystemExit(1)
dest.chmod(0o600)
print('copied')
"""
INSTALL_SQLITE = """
import os
import shutil
import sys
from pathlib import Path
from app.sqlite_backup import backup_database
directory = Path('/data')
if any(directory.iterdir()):
    raise SystemExit(1)
source = Path('/snapshot/battles.sqlite3')
other = source.with_name('rotations.sqlite3')
if shutil.disk_usage(directory).free < source.stat().st_size + (other.stat().st_size if other.exists() else 0) + int(sys.argv[1]):
    raise SystemExit(73)
restored = directory / 'battles.sqlite3'
backup_database(source, restored)
restored.chmod(0o600)
directory.chmod(0o700)
os.chown(restored, 10001, 10001)
if other.is_file():
    rotations = directory / other.name
    backup_database(other, rotations)
    rotations.chmod(0o600)
    os.chown(rotations, 10001, 10001)
os.chown(directory, 10001, 10001)
"""
CHECK_INSTALLED = """
import os
import sqlite3
from contextlib import closing
other = '/data/rotations.sqlite3'
if os.path.exists(other):
    if not os.access(other, os.W_OK):
        raise SystemExit(1)
    with closing(sqlite3.connect('file:' + other + '?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise SystemExit(1)
path = '/data/battles.sqlite3'
if not os.access('/data', os.W_OK) or not os.access(path, os.W_OK):
    raise SystemExit(1)
with closing(sqlite3.connect('file:' + path + '?mode=ro', uri=True)) as db:
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise SystemExit(1)
    if db.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise SystemExit(1)
"""


class DockerVolume:
    def __init__(self, project: str, volume: str, timeout: int, image: str | None = None):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project) or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", volume):
            raise BackupError("Le projet Compose ou le nom du volume est invalide.", 2)
        self.project = project
        self.volume = volume
        self.timeout = timeout
        self.requested_image = image
        self.image = None

    def docker(self, *args: str, timeout: int = 20, check: bool = True) -> str:
        try:
            return subprocess.check_output(
                ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock", *args],
                stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True, timeout=timeout,
            ).strip()
        except (OSError, subprocess.SubprocessError) as error:
            if check:
                if isinstance(error, subprocess.CalledProcessError) and error.returncode == 73:
                    raise BackupError("Espace disque insuffisant dans le volume de restauration.", 73) from None
                raise BackupError("Une opération Docker a échoué ou dépassé le délai imparti.", 69) from None
            return ""

    def select_image(self, *, check_source: bool) -> None:
        if not check_source and self.requested_image:
            self.image = self.docker("image", "inspect", "--format", "{{.Id}}", "--", self.requested_image)
        else:
            matches = self.docker(
                "ps", "--all", "--quiet", "--filter", f"label=com.docker.compose.project={self.project}",
                "--filter", "label=com.docker.compose.service=app",
            ).splitlines()
            if len(matches) != 1 or not re.fullmatch(r"[a-f0-9]{12,64}", matches[0]):
                raise BackupError("Le projet Compose doit contenir exactement un conteneur app.", 69)
            container = matches[0]
            if check_source:
                try:
                    mounts = json.loads(self.docker("inspect", "--format", "{{json .Mounts}}", container))
                except ValueError:
                    raise BackupError("Docker n’a pas renvoyé les montages attendus.", 69) from None
                if not isinstance(mounts, list):
                    raise BackupError("Docker n’a pas renvoyé les montages attendus.", 69)
                data = [mount for mount in mounts if isinstance(mount, dict) and mount.get("Destination") == "/data"]
                if len(data) != 1 or data[0].get("Type") != "volume" or data[0].get("Name") != self.volume:
                    raise BackupError("Le volume /data du conteneur app diffère du volume source attendu.", 69)
                if self.docker("volume", "inspect", "--format", "{{.Driver}}", self.volume) != "local":
                    raise BackupError("Le volume source doit être un volume Docker local.", 69)
            self.image = self.docker("inspect", "--format", "{{.Image}}", container)
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", self.image):
            raise BackupError("L’image locale de Brawliprout est introuvable.", 69)

    def run_image(self, user: str, mounts: list[str], *command: str, chown: bool = False) -> str:
        helper = f"brawliprout-backup-{uuid4().hex}"
        args = ["run", "--rm", "--pull=never", "--name", helper, "--network=none", "--read-only",
                "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user", user, "--entrypoint", "python"]
        if chown:
            args.extend(("--cap-add=CHOWN",))
        for mount in mounts:
            args.extend(("--mount", mount))
        try:
            return self.docker(*args, self.image, *command, timeout=self.timeout)
        except BaseException:
            self.docker("rm", "-f", helper, check=False)
            raise

    @staticmethod
    def data_mount(volume: str, *, read_only: bool) -> str:
        suffix = ",readonly" if read_only else ""
        return f"type=volume,source={volume},target=/data,volume-nocopy{suffix}"

    @staticmethod
    def bind_mount(path: Path, target: str, *, read_only: bool) -> str:
        if "," in str(path):
            raise BackupError("Le chemin du répertoire doit être compatible avec les montages Docker.", 2)
        suffix = ",readonly" if read_only else ""
        return f"type=bind,source={path.absolute()},target={target}{suffix}"

    def measure(self) -> int:
        self.select_image(check_source=True)
        try:
            output = self.run_image(APP_USER, [self.data_mount(self.volume, read_only=True)], "-c", MEASURE_SQLITE)
            size = int(output)
            if size > 0:
                return size
        except (BackupError, ValueError):
            pass
        raise BackupError("La base source est absente, vide ou inaccessible.", 65)

    def snapshot(self, output: Path) -> None:
        os.chown(output.parent, 10001, 10001)
        self.run_image(APP_USER, [self.data_mount(self.volume, read_only=True),
                                  self.bind_mount(output.parent, "/snapshot", read_only=False)],
                       "-m", "app.sqlite_backup", f"/data/{SQLITE_NAME}", f"/snapshot/{SQLITE_NAME}")

    def snapshot_rotations(self, output: Path) -> bool:
        result = self.run_image(APP_USER, [self.data_mount(self.volume, read_only=True),
                                self.bind_mount(output.parent, "/snapshot", read_only=False)],
                                "-c", COPY_ROTATIONS)
        if result not in {"absent", "copied"} or (result == "copied") != output.is_file():
            raise BackupError("Instantané de rotations incomplet.")
        return result == "copied"

    def restore(self, snapshot: Path, *, quarantine: bool, min_free_bytes: int) -> str:
        self.select_image(check_source=False)
        kind = "production" if quarantine else "test"
        restore_id = uuid4().hex
        target = f"brawliprout-restore-{kind}-{restore_id}"
        label = '{{index .Labels "brawliprout.restore.id"}}'
        try:
            created = self.docker("volume", "create", "--driver", "local", "--label", f"brawliprout.restore={kind}",
                                  "--label", f"brawliprout.restore.id={restore_id}", target)
            if created != target or target == self.volume or self.docker("volume", "inspect", "--format", label, target) != restore_id:
                raise BackupError("Docker n’a pas attribué le nouveau volume attendu.", 69)
            mounted = [self.data_mount(target, read_only=False), self.bind_mount(snapshot.parent, "/snapshot", read_only=True)]
            self.run_image("0:0", mounted, "-c", INSTALL_SQLITE, str(min_free_bytes), chown=True)
            self.run_image(APP_USER, [self.data_mount(target, read_only=False)], "-c", CHECK_INSTALLED)
        except BaseException:
            if target != self.volume and self.docker("volume", "inspect", "--format", label, target, check=False) == restore_id:
                self.docker("volume", "rm", target, check=False)
            raise
        return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=os.environ.get("BRAWL_BACKUP_ROOT", "/var/backups/brawliprout"))
    parser.add_argument("--project", default=os.environ.get("BRAWL_BACKUP_PROJECT", "brawliprout-prod"))
    parser.add_argument("--source-volume", default=os.environ.get("BRAWL_BACKUP_VOLUME"))
    operations = parser.add_subparsers(dest="operation", required=True)
    for kind in ("scheduled", *TIERS):
        operations.add_parser(kind)
    encrypt = operations.add_parser("encrypt", help="Chiffre un lot local déjà enregistré.")
    encrypt.add_argument("archive", type=Path)
    recover = operations.add_parser("recover", help="Déchiffre un lot et prépare une copie en quarantaine sans Docker.")
    recover.add_argument("archive", type=Path)
    recover.add_argument("--identity", type=Path, required=True, help="Fichier d’identité age sur la machine de confiance.")
    recover.add_argument("--output", type=Path, required=True, help="Répertoire privé où publier le lot récupéré.")
    restore = operations.add_parser("restore", help="Restaure vers un nouveau volume de test par défaut.")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--image", help="Image locale à utiliser si le conteneur app est absent.")
    restore.add_argument("--production-candidate", action="store_true", help="Prépare un volume en quarantaine.")
    restore.add_argument("--confirm", help="Saisir QUARANTAINE pour préparer un candidat de production.")
    args = parser.parse_args(argv)
    try:
        if args.operation == "restore" and args.production_candidate and args.confirm != CONFIRM_QUARANTINE:
            raise BackupError("La préparation de production exige la confirmation QUARANTAINE.", 2)
        if args.operation == "recover":
            reserve = configured_int("BRAWL_BACKUP_MIN_FREE_MIB", 256) * BLOCK_SIZE
            archive = recover_backup(
                args.archive, args.identity, args.output, reserve=reserve, timeout=configured_int("BRAWL_BACKUP_TIMEOUT_SECONDS", 900),
            )
            print(f"Lot de récupération vérifié et mis en quarantaine {archive}")
            return 0
        if os.name == "nt" or os.geteuid() != 0:
            raise BackupError("L’outil Docker s’exécute sous Linux avec sudo.", 2)
        os.umask(0o077)
        plan = Retention.from_environment()
        timeout = configured_int("BRAWL_BACKUP_TIMEOUT_SECONDS", 900)
        if args.operation == "encrypt":
            recipient = configured_recipient()
            if recipient is None:
                raise BackupError("Active BRAWL_BACKUP_AGE_ENABLED pour chiffrer un lot.", 2)
            archive = encrypt_backup(args.root, args.archive, recipient, reserve=plan.min_free_bytes, timeout=timeout,
                                     reader_gid=configured_reader_gid())
            print(f"Lot chiffré vérifié {archive}")
            return 0

        engine = DockerVolume(args.project, args.source_volume or f"{args.project}_data", timeout, getattr(args, "image", None))
        if args.operation == "restore":
            volume = restore_backup(args.root, args.archive, engine, min_free_bytes=plan.min_free_bytes,
                                    quarantine=args.production_candidate)
            print(f"Volume restauré et contrôlé {volume}")
        else:
            recipient = configured_recipient()
            gid = configured_reader_gid() if recipient is not None else None
            for archive in create_backup(args.root, args.operation, plan, engine, age_recipient=recipient,
                                         age_timeout=timeout, reader_gid=gid):
                print(f"Sauvegarde locale vérifiée {archive}")
                if recipient is not None:
                    encrypted = args.root / "encrypted" / archive.relative_to(args.root)
                    encrypted = encrypted.with_name(encrypted.name + ".age")
                    print(f"Lot chiffré vérifié {encrypted}")
        return 0
    except BackupError as error:
        print(str(error), file=sys.stderr)
        return error.code
    except InvalidBackup as error:
        print(str(error), file=sys.stderr)
        return 65
    except (gzip.BadGzipFile, EOFError, sqlite3.Error, zlib.error):
        print("Vérification SQLite ou gzip en échec.", file=sys.stderr)
        return 65
    except OSError as error:
        if error.errno == errno.ENOSPC:
            print("Espace disque insuffisant.", file=sys.stderr)
            return 73
        print("Accès au disque ou publication du lot en échec.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Opération interrompue.", file=sys.stderr)
        return 130


def stop(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    raise SystemExit(main())
