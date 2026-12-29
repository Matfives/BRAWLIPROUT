import gzip
import os
import shutil
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace

import pytest

from app import accounts, map_center
from app.admin_access import is_admin
from app.battle_archive import read_archive
from app.sqlite_backup import InvalidBackup, verify_database
from scripts import brawliprout_backup as backups
from test_automated_backup import (
    PLAN, TAG, USER, WHEN, SimulatedDocker, add_security_requests, archive_one, read_database, source_database,
)
from test_account_pages import PASSWORD


@pytest.fixture
def age_keys(tmp_path):
    keygen = shutil.which("age-keygen")
    if not keygen or not shutil.which("age"):
        pytest.skip("Les exécutables officiels age et age-keygen sont nécessaires.")
    with TemporaryDirectory(prefix="identities-", dir=tmp_path) as directory:
        pairs = []
        for name in ("fixture", "other"):
            identity = Path(directory) / f"{name}.agekey"
            subprocess.run([keygen, "-o", str(identity)], capture_output=True, check=True, timeout=15)
            recipient = subprocess.check_output(
                [keygen, "-y", str(identity)], stderr=subprocess.DEVNULL, text=True, timeout=15,
            ).strip()
            pairs.append((identity, recipient))
        yield pairs


def sealed_bundle(root, archive):
    return backups.Bundle.read(root / "encrypted" / archive.parent.parent.name / archive.parent.name, encrypted=True)


@pytest.fixture
def encrypted_backup(tmp_path, source_database, age_keys):
    source, _, _ = source_database
    _, recipient = age_keys[0]
    root = tmp_path / "archives"
    [plain] = backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN, age_recipient=recipient)
    return root, plain, sealed_bundle(root, plain)


def test_real_age_round_trip_then_restore_to_an_independent_quarantine_volume(
    tmp_path, source_database, age_keys, registration_mailer,
):
    source, session, owner = source_database
    add_security_requests(source.path, session, owner, registration_mailer)
    identity, recipient = age_keys[0]
    root = tmp_path / "archives"
    cache = map_center.cache_path(source.path)
    cache.write_bytes(b"fixture-only")
    with map_center.writer_lock(cache) as acquired:
        assert acquired
        daily, weekly = backups.create_backup(root, "scheduled", PLAN, source, now=WHEN, age_recipient=recipient)
    encrypted = sealed_bundle(root, daily)
    encrypted.verify_digest()
    assert sealed_bundle(root, weekly).archive.samefile(encrypted.archive)
    assert set(encrypted.directory.iterdir()) == {encrypted.archive, encrypted.checksum}
    assert daily.is_file() and weekly.is_file()
    if os.name != "nt":
        assert encrypted.directory.stat().st_mode & 0o777 == 0o700
        assert all(file.stat().st_mode & 0o777 == 0o600 for file in encrypted.directory.iterdir())
    decrypted = subprocess.check_output(
        ["age", "--decrypt", "--identity", str(identity), str(encrypted.archive)], stderr=subprocess.DEVNULL,
        timeout=15,
    )
    assert decrypted == daily.read_bytes()

    output = tmp_path / "recovery"
    recovered = backups.recover_backup(encrypted.archive, identity, output, reserve=1, timeout=15)
    engine = SimulatedDocker(tmp_path)
    volume = backups.restore_backup(root, recovered, engine, min_free_bytes=1, quarantine=True)
    restored = tmp_path / volume / backups.SQLITE_NAME
    verify_database(restored)
    assert cache.read_bytes() == b"fixture-only"
    assert not list(restored.parent.glob("*.rotations.*"))
    assert read_archive(restored, TAG) == read_archive(source.path, TAG)
    assert read_database(restored, "SELECT trophies FROM account_trophy_points") == [(12345,)]
    query = "SELECT * FROM ranked_profile_points ORDER BY player_tag, recorded_at"
    assert read_database(restored, query) == read_database(source.path, query)
    assert accounts.read_favorites(restored, owner) == accounts.read_favorites(source.path, owner)
    assert not is_admin(restored, owner) and not accounts.authenticate(restored, USER, PASSWORD)
    assert not accounts.read_primary_tags(restored) and accounts.read_primary_tags(source.path) == {TAG}
    assert read_database(restored, "SELECT COUNT(*) FROM brawliprout_email_verifications") == [(0,)]
    assert accounts.read_account(restored, session) is None and accounts.read_account(source.path, session)
    # add_security_requests crée un second administrateur sans profil principal.
    for table, count in (("retention_accounts", 2), ("retention_players", 1)):
        assert read_database(source.path, f"SELECT COUNT(*) FROM {table}") == [(count,)]
        assert read_database(restored, f"SELECT COUNT(*) FROM {table}") == [(0,)]
    recovered_hash = backups.digest(recovered)
    with pytest.raises(backups.BackupError, match="existe déjà"):
        backups.recover_backup(encrypted.archive, identity, output, reserve=1, timeout=15)
    assert backups.digest(recovered) == recovered_hash and not list(output.glob(".pending-*"))


def test_encrypted_legacy_backup_without_ranked_history_still_recovers(tmp_path, source_database, age_keys):
    source, _, _ = source_database
    with closing(sqlite3.connect(source.path)) as db, db:
        db.execute("DROP TABLE ranked_profile_points")
        db.execute("DROP TABLE club_preferences")
        db.execute("DROP TABLE club_snapshots")
        db.execute("DROP TABLE retention_accounts")
        db.execute("DROP TABLE retention_players")
    identity, recipient = age_keys[0]
    root = tmp_path / "legacy"
    [plain] = backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN, age_recipient=recipient)
    encrypted = sealed_bundle(root, plain)
    recovered = backups.recover_backup(encrypted.archive, identity, tmp_path / "output", reserve=1, timeout=15)
    restored = tmp_path / "legacy.sqlite3"
    backups.unpack_verified(recovered, restored, 1)
    verify_database(restored, quarantine=True)
    assert read_database(restored, "PRAGMA table_info(ranked_profile_points)") == []
    assert read_database(restored, "PRAGMA table_info(club_snapshots)") == []
    for table in ("retention_accounts", "retention_players"):
        assert read_database(restored, f"PRAGMA table_info({table})") == []
    assert read_archive(restored, TAG) == read_archive(source.path, TAG)
    assert read_database(restored, "SELECT COUNT(*) FROM brawliprout_sessions") == [(0,)]


def test_recovery_cli_runs_without_docker(tmp_path, encrypted_backup, age_keys, monkeypatch, capsys):
    _, _, encrypted = encrypted_backup
    identity, _ = age_keys[0]
    output = tmp_path / "recovery"
    monkeypatch.setenv("BRAWL_BACKUP_MIN_FREE_MIB", "1")
    assert backups.main(["recover", str(encrypted.archive), "--identity", str(identity), "--output", str(output)]) == 0
    assert list(output.glob("*/*.sqlite3.gz"))
    assert str(identity) not in capsys.readouterr().out


def test_wrong_private_key_leaves_no_recovery_bundle(tmp_path, encrypted_backup, age_keys):
    _, _, encrypted = encrypted_backup
    identity, _ = age_keys[1]
    output = tmp_path / "recovery"
    with pytest.raises(backups.BackupError, match="Déchiffrement age refusé"):
        backups.recover_backup(encrypted.archive, identity, output, reserve=1, timeout=15)
    assert not list(output.glob("brawliprout-*")) and not list(output.glob(".pending-*"))
    encrypted.verify_digest()


def test_ciphertext_with_valid_age_and_gzip_still_requires_a_brawliprout_database(
    tmp_path, encrypted_backup, age_keys,
):
    _, _, encrypted = encrypted_backup
    identity, recipient = age_keys[0]
    ciphertext = subprocess.check_output(
        ["age", "--encrypt", "--recipient", recipient], input=gzip.compress(b"not SQLite"),
        stderr=subprocess.DEVNULL, timeout=15,
    )
    encrypted.archive.write_bytes(ciphertext)
    encrypted.checksum.unlink()
    backups.write_checksum(encrypted)
    output = tmp_path / "recovery"
    with pytest.raises(InvalidBackup, match="SQLite"):
        backups.recover_backup(encrypted.archive, identity, output, reserve=1, timeout=15)
    assert not list(output.glob("brawliprout-*")) and not list(output.glob(".pending-*"))


@pytest.mark.parametrize("damage", ["modified", "truncated"])
@pytest.mark.parametrize("replace_checksum", [False, True])
def test_damaged_ciphertext_is_rejected_even_with_a_recomputed_checksum(
    tmp_path, encrypted_backup, age_keys, damage, replace_checksum,
):
    _, _, encrypted = encrypted_backup
    identity, _ = age_keys[0]
    output = tmp_path / "recovery"
    payload = bytearray(encrypted.archive.read_bytes())
    if damage == "modified":
        payload[-20] ^= 1
    else:
        del payload[-20:]
    encrypted.archive.write_bytes(payload)
    if replace_checksum:
        encrypted.checksum.unlink()
        backups.write_checksum(encrypted)
        expected = pytest.raises(backups.BackupError, match="Déchiffrement age refusé")
    else:
        expected = pytest.raises(InvalidBackup, match="SHA-256")
    with expected:
        backups.recover_backup(encrypted.archive, identity, output, reserve=1, timeout=15)
    assert not list(output.glob("brawliprout-*")) and not list(output.glob(".pending-*"))


def test_invalid_public_key_does_not_publish_or_prune(tmp_path, source_database, age_keys):
    source, _, _ = source_database
    _, recipient = age_keys[0]
    root = tmp_path / "archives"
    old = archive_one(root, source, now=WHEN - timedelta(days=30))
    wrong = recipient[:-1] + ("q" if recipient[-1] != "q" else "p")
    with pytest.raises(backups.BackupError, match="Chiffrement age refusé") as error:
        backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN, age_recipient=wrong)
    assert wrong not in str(error.value)
    assert old.is_file() and len(list((root / "pre-deploy").glob("*/*.sqlite3.gz"))) == 2
    assert not list((root / "encrypted").rglob("*.age")) and not list(root.glob(".pending-*"))


def test_existing_gzip_with_matching_checksum_is_checked_before_encryption(
    tmp_path, source_database, monkeypatch,
):
    source, _, _ = source_database
    root = tmp_path / "archives"
    plain = archive_one(root, source)
    bundle = backups.Bundle.read(plain.parent)
    plain.write_bytes(gzip.compress(b"not SQLite"))
    bundle.checksum.unlink()
    backups.write_checksum(bundle)
    monkeypatch.setattr(backups, "run_age", lambda *_, **_options: pytest.fail("Le lot invalide ne doit pas être chiffré."))
    with pytest.raises(InvalidBackup, match="SQLite"):
        backups.encrypt_backup(root, plain, "age1" + "q" * 58, reserve=1, timeout=15)
    assert not (root / "encrypted").exists()


@pytest.mark.parametrize("recipient", ["", "ssh-ed25519 fictif"])
def test_only_dedicated_native_age_recipients_are_accepted(tmp_path, source_database, recipient):
    source, _, _ = source_database
    root = tmp_path / "archives"
    with pytest.raises(backups.BackupError, match="clé publique age native"):
        backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN, age_recipient=recipient)
    assert list((root / "pre-deploy").glob("*/*.sqlite3.gz")) and not (root / "encrypted").exists()


def test_missing_age_leaves_valid_local_backups_and_supports_the_disabled_default(
    tmp_path, source_database, monkeypatch,
):
    source, _, _ = source_database
    root = tmp_path / "archives"
    monkeypatch.setattr(backups.shutil, "which", lambda _name: None)
    monkeypatch.delenv("BRAWL_BACKUP_AGE_ENABLED", raising=False)
    monkeypatch.setenv("BRAWL_BACKUP_AGE_RECIPIENT", "age1" + "q" * 58)
    assert backups.configured_recipient() is None
    [plain] = backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN)
    assert not (root / "encrypted").exists()

    monkeypatch.setenv("BRAWL_BACKUP_AGE_ENABLED", "1")
    with pytest.raises(backups.BackupError, match="age est introuvable") as error:
        backups.encrypt_backup(root, plain, backups.configured_recipient(), reserve=1, timeout=15)
    assert error.value.code == 69
    backups.Bundle.read(plain.parent).verify_digest()
    assert not list((root / "encrypted").rglob("*.age")) and not list(root.glob(".pending-*"))


def test_low_disk_space_blocks_encryption_and_recovery(
    tmp_path, encrypted_backup, age_keys, source_database, monkeypatch,
):
    root, _, encrypted = encrypted_backup
    identity, recipient = age_keys[0]
    source, _, _ = source_database
    next_archive = archive_one(root, source, now=WHEN + timedelta(seconds=1))
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _: SimpleNamespace(free=backups.BLOCK_SIZE))
    with pytest.raises(backups.BackupError, match="Espace disque insuffisant") as error:
        backups.encrypt_backup(root, next_archive, recipient, reserve=1, timeout=15)
    assert error.value.code == 73 and not list(root.glob(".pending-*"))
    output = tmp_path / "recovery"
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    with pytest.raises(backups.BackupError, match="Espace disque insuffisant") as error:
        backups.recover_backup(encrypted.archive, identity, output, reserve=1, timeout=15)
    assert error.value.code == 73 and not list(output.glob("brawliprout-*")) and not list(output.glob(".pending-*"))


def test_interrupted_age_process_leaves_no_publishable_ciphertext(tmp_path, source_database, age_keys, monkeypatch):
    source, _, _ = source_database
    root = tmp_path / "archives"
    _, recipient = age_keys[0]

    def interrupt(command, *, stdout, **_kwargs):
        assert command[1:3] == ["--encrypt", "--recipient"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=stdout, stderr=subprocess.DEVNULL) as child:
            child.stdin.write(b"donnees de test sans fin de flux")
            child.stdin.flush()
            child.terminate()
            child.wait(timeout=10)
        raise KeyboardInterrupt

    monkeypatch.setattr(backups.subprocess, "run", interrupt)
    with pytest.raises(KeyboardInterrupt):
        backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN, age_recipient=recipient)
    [plain] = (root / "pre-deploy").glob("*/*.sqlite3.gz")
    backups.Bundle.read(plain.parent).verify_digest()
    assert not list((root / "encrypted").rglob("*.age")) and not list(root.glob(".pending-*"))


def test_concurrent_encryption_rejects_second_process_without_replacing_the_lot(
    tmp_path, source_database, age_keys, monkeypatch,
):
    source, _, _ = source_database
    _, recipient = age_keys[0]
    root = tmp_path / "archives"
    plain = archive_one(root, source)
    started, release = Event(), Event()
    run_age = backups.run_age

    def hold(*args, **kwargs):
        started.set()
        assert release.wait(15)
        return run_age(*args, **kwargs)

    monkeypatch.setattr(backups, "run_age", hold)
    retry = """
import sys
from pathlib import Path
from scripts import brawliprout_backup as backups
try:
    backups.encrypt_backup(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], reserve=1, timeout=15)
except backups.BackupError as error:
    raise SystemExit(error.code) from None
"""
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(backups.encrypt_backup, root, plain, recipient, reserve=1, timeout=15)
        try:
            assert started.wait(10)
            assert not list((root / "encrypted").rglob("*.age"))
            second = subprocess.run(
                [sys.executable, "-c", retry, str(root), str(plain), recipient], capture_output=True, timeout=10,
            )
            assert second.returncode == 75
        finally:
            release.set()
        assert first.result(timeout=15) == sealed_bundle(root, plain).archive
    checksum = sealed_bundle(root, plain).expected_digest()
    with pytest.raises(backups.BackupError, match="existe déjà"):
        backups.encrypt_backup(root, plain, recipient, reserve=1, timeout=15)
    assert sealed_bundle(root, plain).expected_digest() == checksum
