"""Vérifie le flux Linux des sauvegardes avec les volumes du test Compose."""

import shutil
import subprocess
from contextlib import ExitStack, contextmanager
from pathlib import Path

from app.sqlite_backup import InvalidBackup, verify_database
from scripts.brawliprout_backup import (
    APP_USER, CHECK_INSTALLED, SQLITE_NAME, BackupError, Bundle, DockerVolume, Retention,
    create_backup, recover_backup, restore_backup, unpack_verified,
)

SNAPSHOT_CHECK = """
import os
import runpy
import socket

assert os.geteuid() == os.getegid() == 10001, "UID ou GID inattendu"
assert os.statvfs("/data").f_flag & os.ST_RDONLY, "Le volume source est accessible en écriture"
assert {name for _, name in socket.if_nameindex()} == {"lo"}, "Le conteneur a accès au réseau"
runpy.run_module("app.sqlite_backup", run_name="__main__", alter_sys=True)
print("Copie SQLite auditée")
"""

FIXTURE = Path(__file__).with_name("backup_test_fixture.py")


class AuditedVolume(DockerVolume):
    def __init__(self, project, volume):
        super().__init__(project, volume, timeout=60)
        self.started_helpers = set()
        self.created_volumes = set()
        self.checked_snapshot = False
        self.reject_installation = False
        self.checked_failed_installation = False

    def docker(self, *args, timeout=20, check=True):
        if args[0] == "run":
            self.started_helpers.add(args[args.index("--name") + 1])
        elif args[:2] == ("volume", "create"):
            self.created_volumes.add(args[-1])
        return super().docker(*args, timeout=timeout, check=check)

    def run_image(self, user, mounts, *command, chown=False):
        if command[:2] == ("-m", "app.sqlite_backup"):
            try:
                marker = super().run_image(user, mounts, "-c", SNAPSHOT_CHECK, *command[2:], chown=chown)
            except BackupError as error:
                raise AssertionError(
                    "Copie SQLite en échec. Contrôler UID/GID, lecture seule et réseau du conteneur."
                ) from error
            assert marker == "Copie SQLite auditée", "Les protections du conteneur n’ont pas été contrôlées."
            self.checked_snapshot = True
            return ""
        if self.reject_installation and command == ("-c", CHECK_INSTALLED):
            # Provoque un échec Docker après la copie vers le nouveau volume.
            self.checked_failed_installation = True
            command = (
                "-c", f"from pathlib import Path\nraise SystemExit(73 if Path('/data/{SQLITE_NAME}').is_file() else 1)",
            )
        return super().run_image(user, mounts, *command, chown=chown)

    def leftovers(self):
        containers = self.docker("ps", "--all", "--format", "{{.Names}}").splitlines()
        volumes = self.docker("volume", "ls", "--quiet").splitlines()
        return self.started_helpers.intersection(containers), self.created_volumes.intersection(volumes)

    def check_cleanup(self):
        containers, volumes = self.leftovers()
        for container in containers:
            self.docker("rm", "-f", container)
        for volume in volumes - {self.volume}:
            self.docker("volume", "rm", volume)
        assert not containers and not volumes, "Une ressource Docker de sauvegarde ou de restauration a subsisté."


def check_volume(engine, fixture, volume, mode, fixture_args):
    mount = engine.data_mount(volume, read_only=True)
    try:
        engine.run_image(APP_USER, [mount], "-c", fixture, mode, f"/data/{SQLITE_NAME}", *fixture_args)
    except BackupError as error:
        raise AssertionError(f"Contrôle SQLite ou des accès restaurés en échec ({mode}).") from error


def check_rejections(engine, directory, root, bundle, reserve):
    corrupt = Bundle(directory / "corrupt" / bundle.directory.name, bundle.date)
    corrupt.directory.mkdir(mode=0o700, parents=True)
    shutil.copyfile(bundle.checksum, corrupt.checksum)
    corrupt.archive.write_bytes(bundle.archive.read_bytes() + b"corruption de test")
    try:
        restore_backup(root, corrupt.archive, engine, min_free_bytes=reserve)
    except InvalidBackup as error:
        assert "SHA-256" in str(error), "Le refus doit être lié à l’empreinte du fichier corrompu."
    else:
        raise AssertionError("Une sauvegarde corrompue a été acceptée.")
    assert not engine.created_volumes, "Un volume a été créé pour une sauvegarde corrompue."

    engine.reject_installation = True
    try:
        restore_backup(root, bundle.archive, engine, min_free_bytes=reserve)
    except BackupError as error:
        assert error.code == 73 and engine.checked_failed_installation and len(engine.created_volumes) == 1, (
            "L’échec Docker attendu n’a pas été provoqué."
        )
    else:
        raise AssertionError("La restauration a ignoré l’échec du contrôle du volume.")
    finally:
        engine.reject_installation = False
    engine.check_cleanup()
    assert not list(root.glob(".pending-*")), "Un fichier de travail n’a pas été nettoyé."
    print("Gzip corrompu refusé et nouveau volume nettoyé après un échec Docker.", flush=True)


@contextmanager
def managed_restore(primary, directory, fixture_args, *, test_systemd, test_age):
    engine = AuditedVolume(primary.name, primary.volume)
    fixture = FIXTURE.read_text(encoding="utf-8")
    root = directory / "archives"
    plan = Retention()
    recipient = None
    try:
        if test_age:
            identity = directory / "test-only.agekey"
            subprocess.run(["age-keygen", "-o", str(identity)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           check=True, timeout=15)
            recipient = subprocess.check_output(["age-keygen", "-y", str(identity)], stderr=subprocess.DEVNULL,
                                                text=True, timeout=15).strip()
        primary.run("exec", "-T", "app", "python", "-", "seed", f"/data/{SQLITE_NAME}", *fixture_args, script=fixture)
        [archive] = create_backup(root, "pre-deploy", plan, engine, age_recipient=recipient)
        assert engine.checked_snapshot, "La création de la sauvegarde doit passer par le conteneur audité."
        print("Copie SQLite sous UID/GID 10001, volume source en lecture seule et réseau désactivé.", flush=True)
        check_volume(engine, fixture, primary.volume, "source", fixture_args)

        bundle = Bundle.read(archive.parent)
        decoded = directory / SQLITE_NAME
        unpack_verified(archive, decoded, plan.min_free_bytes)
        verify_database(decoded)
        print("Gzip, SHA-256, integrity_check et foreign_key_check vérifiés.", flush=True)
        check_rejections(engine, directory, root, bundle, plan.min_free_bytes)

        quarantine_archive = archive
        if test_age:
            encrypted = Bundle.read(root / "encrypted" / "pre-deploy" / archive.parent.name, encrypted=True)
            quarantine_archive = recover_backup(
                encrypted.archive, identity, directory / "recovery", reserve=plan.min_free_bytes, timeout=45,
            )
            print("Lot .age vérifié, déchiffré et préparé en quarantaine.", flush=True)

        if test_systemd:
            from scripts.check_backup_systemd import check_runtime

            check_runtime(primary.name, primary.volume, age_recipient=recipient)

        with ExitStack() as stack:
            restored_volumes = {primary.volume}
            for mode in ("quarantine", "restored"):
                source = quarantine_archive if mode == "quarantine" else archive
                volume = restore_backup(root, source, engine, min_free_bytes=plan.min_free_bytes,
                                        quarantine=mode == "quarantine")
                assert volume in engine.created_volumes and volume not in restored_volumes, (
                    "Le volume restauré doit être distinct du volume source et de l’autre restauration."
                )
                restored_volumes.add(volume)
                stack.callback(engine.docker, "volume", "rm", volume)
                check_volume(engine, fixture, volume, mode, fixture_args)
            print("Sessions et codes invalidés dans les deux copies. Accès sensibles neutralisés en quarantaine.", flush=True)
            yield volume
            check_volume(engine, fixture, primary.volume, "source", fixture_args)
            bundle.verify_digest()
    finally:
        engine.check_cleanup()
