import gzip
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from shutil import disk_usage
from time import time

import pytest

from app import accounts, email_verification, main
from app.account_deletion import AccountDeletion
from app.account_pages import SESSION_COOKIE
from app.account_security import AccountSecurity
from app.admin_access import is_admin, set_admin
from app.battle_archive import read_archive, save_battles
from app.clubs import change as change_club
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from app.ranked_history import save_ranked_profile
from app.skin_collection import read_skin_collection, set_manual_skin
from app.sqlite_backup import InvalidBackup, backup_database, verify_database
from app.trophy_history import save_trophy_points
from scripts import brawliprout_backup as backups
from test_account_pages import PASSWORD
from test_account_settings import _login

TAG = "#8JADE"
USER = "JadeFictive"
EMAIL = "jadetest@example.net"
WHEN = datetime(2026, 12, 13, 3, 0, tzinfo=timezone.utc)  # Dimanche, 04 h à Paris.
PLAN = backups.Retention(min_free_bytes=1)


class LocalSource:
    def __init__(self, path):
        self.path = path

    def measure(self):
        return self.path.stat().st_size

    def snapshot(self, output):
        backup_database(self.path, output)


@pytest.fixture
def source_database(archive_path, battlelog):
    token = accounts.create_account(archive_path, USER, PASSWORD)
    owner = accounts.read_account(archive_path, token)
    assert accounts.save_primary_profile(archive_path, token, TAG, "Jade de test")
    assert accounts.set_favorite(archive_path, token, "#ABC", name="Favori fictif")
    assert set_admin(archive_path, USER, enabled=True) == owner.id
    save_prestige_goal(archive_path, TAG, 16000001, "Colt", 2, account_id=owner.id)
    set_manual_skin(archive_path, TAG, 29000002, owned=True, account_id=owner.id)
    save_battles(archive_path, TAG, battlelog["items"][:1])
    save_trophy_points(archive_path, TAG, {
        "trophies": 12345,
        "brawlers": [{"id": 16000001, "name": "COLT", "trophies": 500, "prestigeLevel": 0}],
    })
    save_ranked_profile(archive_path, TAG, {"rankedRank": 1}, WHEN - timedelta(days=1))
    save_ranked_profile(archive_path, TAG, {"rankedRankName": "Or I", "rankedElo": 3010, "rankedSeasonId": 2}, WHEN)
    save_ranked_profile(archive_path, "#ABC", {"rankedElo": 0}, WHEN)
    club = {"tag": "#ABC", "name": "Orage", "members": [], "trophies": 0}
    for action in ("favorite", "follow"):
        change_club(archive_path, token, "#ABC", action, (club, WHEN))
    return LocalSource(archive_path), token, owner.id


def archive_one(root, source, kind="pre-deploy", now=WHEN):
    [archive] = backups.create_backup(root, kind, PLAN, source, now=now)
    return archive


def read_database(path, query):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(query).fetchall()


def test_compressed_backup_is_verified_and_published_with_restrictive_permissions(tmp_path, source_database):
    source, _, _ = source_database
    root = tmp_path / "sauvegardes"
    archive = archive_one(root, source)
    assert archive.parent.parent == root / "pre-deploy"
    assert archive.name == "brawliprout-2026-12-13_03-00-00.000000Z.sqlite3.gz"
    bundle = backups.Bundle.read(archive.parent)
    bundle.verify_digest()
    assert bundle.checksum.read_text(encoding="ascii") == f"{backups.digest(archive)}  {archive.name}\n"
    restored = tmp_path / "lecture.sqlite3"
    backups.unpack_verified(archive, restored, 1)
    verify_database(restored)
    assert read_archive(source.path, TAG) == read_archive(restored, TAG)
    for table in ("retention_accounts", "retention_players"):
        query = f"SELECT * FROM {table}"
        expected = read_database(source.path, query)
        assert expected and read_database(restored, query) == expected
    assert not list(root.glob(".pending-*"))
    if os.name != "nt":
        assert all(path.stat().st_mode & 0o077 == 0 for path in (root, archive.parent, archive, bundle.checksum))


def test_online_backup_uses_only_committed_writes_in_the_wal(tmp_path, source_database):
    source, _, owner = source_database
    with closing(sqlite3.connect(source.path)) as writer:
        assert writer.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
        writer.execute("UPDATE brawliprout_favorites SET player_name = 'Depuis le WAL'")
        writer.commit()
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE brawliprout_favorites SET player_name = 'Écriture non validée'")
        assert source.path.with_suffix(".sqlite3-wal").stat().st_size > 0
        archive = archive_one(tmp_path / "copies", source)
        writer.rollback()
    restored = tmp_path / "copie.sqlite3"
    backups.unpack_verified(archive, restored, 1)
    assert accounts.read_favorites(restored, owner) == [accounts.FavoritePlayer("#ABC", "Depuis le WAL")]
    assert read_database(restored, "PRAGMA journal_mode") == [("delete",)]


@pytest.mark.parametrize("corruption", ["archive", "manifest", "gzip_valide_en_sha_mais_corrompu", "sqlite"])
def test_corrupt_backup_does_not_create_a_volume(tmp_path, source_database, corruption):
    source, _, _ = source_database
    root = tmp_path / "copies"
    archive = archive_one(root, source)
    bundle = backups.Bundle.read(archive.parent)
    if corruption == "archive":
        archive.write_bytes(archive.read_bytes()[:-4])
    elif corruption == "manifest":
        bundle.checksum.write_text("mauvaise empreinte", encoding="ascii")
    else:
        archive.write_bytes(b"Flux incomplet" if corruption.startswith("gzip") else gzip.compress(b"Pas une base"))
        bundle.checksum.write_bytes(f"{backups.digest(archive)}  {archive.name}\n".encode("ascii"))

    class NoVolume:
        def restore(self, *_args, **_kwargs):
            pytest.fail("Un lot invalide ne doit pas atteindre Docker.")

    with pytest.raises(InvalidBackup):
        backups.restore_backup(root, archive, NoVolume(), min_free_bytes=1)
    assert not list(root.glob(".pending-*"))


@pytest.mark.parametrize("invalid_source", ["absente", "autre_base", "sans_donnees", "relation_incoherente"])
def test_invalid_source_never_publishes_or_applies_retention(tmp_path, source_database, invalid_source):
    source, _, _ = source_database
    root = tmp_path / "copies"
    old = archive_one(root, source, now=WHEN - timedelta(days=30))
    invalid = tmp_path / "invalide.sqlite3"
    if invalid_source != "absente":
        with closing(sqlite3.connect(invalid)) as db, db:
            if invalid_source == "autre_base":
                db.execute("CREATE TABLE hors_application (id INTEGER)")
            else:
                db.executescript(accounts.SCHEMA)
                save_battles(invalid, TAG, [])
                if invalid_source == "relation_incoherente":
                    db.execute("INSERT INTO brawliprout_favorites VALUES (999, '#ABC', 'Sans compte')")
    error = FileNotFoundError if invalid_source == "absente" else InvalidBackup
    with pytest.raises(error):
        archive_one(root, LocalSource(invalid))
    assert old.is_file()
    assert not list(root.glob(".pending-*"))
    assert invalid.exists() == (invalid_source != "absente")


def test_invalid_ranked_table_cannot_replace_a_good_backup(tmp_path, source_database):
    source, _, _ = source_database
    root = tmp_path / "copies"
    old = archive_one(root, source, now=WHEN - timedelta(days=30))
    with closing(sqlite3.connect(source.path)) as db, db:
        db.execute("ALTER TABLE ranked_profile_points RENAME COLUMN last_seen TO other")
    with pytest.raises(InvalidBackup, match="relevés Classé"):
        archive_one(root, source)
    assert list(root.rglob("*.sqlite3.gz")) == [old]
    assert not list(root.glob(".pending-*"))


def test_low_disk_space_blocks_backup_before_snapshot(tmp_path, source_database, monkeypatch):
    source, _, _ = source_database
    stats = disk_usage(tmp_path)
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _path: stats._replace(free=1))
    monkeypatch.setattr(source, "snapshot", lambda _path: pytest.fail("La copie doit être évitée."))
    with pytest.raises(backups.BackupError, match="Espace disque insuffisant") as failure:
        archive_one(tmp_path / "copies", source)
    assert failure.value.code == 73


def test_interruption_during_publication_cleans_staging_and_keeps_last_backup(tmp_path, source_database, monkeypatch):
    source, _, _ = source_database
    root = tmp_path / "copies"
    old = archive_one(root, source, now=WHEN - timedelta(days=30))
    original = backups.compress_snapshot

    def interrupted(*args):
        original(*args)
        raise KeyboardInterrupt

    with monkeypatch.context() as simulate:
        simulate.setattr(backups, "compress_snapshot", interrupted)
        with pytest.raises(KeyboardInterrupt):
            archive_one(root, source)
    assert not list(root.glob(".pending-*"))
    assert list((root / "pre-deploy").iterdir()) == [old.parent]
    backups.Bundle.read(old.parent).verify_digest()
    assert archive_one(root, source).exists() and not old.exists()


def test_second_process_cannot_start_a_backup_with_the_lock_held(tmp_path, source_database):
    source, _, _ = source_database
    root = tmp_path / "copies"
    code = """
from pathlib import Path
import sys
from scripts.brawliprout_backup import backup_lock
with backup_lock(Path(sys.argv[1])):
    print('verrou acquis', flush=True)
    input()
"""
    with subprocess.Popen([sys.executable, "-c", code, str(root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as holder:
        try:
            assert holder.stdout.readline().strip() == "verrou acquis"
            with pytest.raises(backups.BackupError, match="déjà en cours") as failure:
                archive_one(root, source)
            assert failure.value.code == 75
        finally:
            holder.communicate("terminer\n", timeout=10)
    assert holder.returncode == 0 and archive_one(root, source).is_file()


def test_retention_uses_utc_age_prunes_all_tiers_and_preserves_foreign_files(tmp_path, source_database):
    source, _, _ = source_database
    root = tmp_path / "copies"
    backups.private_directory(root)
    for kind in backups.TIERS:
        backups.private_directory(root / kind)

    def seed(kind, days):
        stamp = WHEN - timedelta(days=days)
        return backups.compress_snapshot(source.path, root / kind / stamp.strftime(backups.STAMP), stamp)

    expired = [seed("daily", 7), seed("weekly", 28), seed("pre-deploy", 14)]
    retained = [seed("daily", 6), seed("weekly", 27), seed("pre-deploy", 13)]
    foreign = seed("daily", 60)
    note = foreign.directory / "notes.txt"
    note.write_text("fichier étranger", encoding="utf-8")
    corrupt = seed("daily", 50)
    corrupt.archive.write_bytes(b"donnees suspectes")
    unrelated = root / "pre-deploy" / "ancienne-copie.sqlite3.gz"
    unrelated.write_text("hors du périmètre", encoding="utf-8")
    newest = archive_one(root, source, kind="daily")
    assert all(not bundle.directory.exists() for bundle in expired)
    assert all(bundle.archive.is_file() for bundle in retained)
    assert note.is_file() and unrelated.is_file() and corrupt.archive.is_file()
    backups.Bundle.read(newest.parent).verify_digest()


def test_scheduled_sunday_and_catch_up_use_one_snapshot_for_two_tiers(tmp_path, source_database, monkeypatch):
    source, _, _ = source_database
    snapshots = []

    def snapshot(path):
        snapshots.append(path)
        backup_database(source.path, path)

    monkeypatch.setattr(source, "snapshot", snapshot)
    root = tmp_path / "copies"
    daily, weekly = backups.create_backup(root, "scheduled", PLAN, source, now=WHEN)
    assert daily.samefile(weekly) and len(snapshots) == 1
    [monday] = backups.create_backup(root, "scheduled", PLAN, source, now=WHEN + timedelta(days=1))
    assert monday.parent.parent.name == "daily"
    [daily, weekly] = backups.create_backup(root, "scheduled", PLAN, source, now=WHEN + timedelta(days=8))
    assert daily.samefile(weekly) and weekly.parent.parent.name == "weekly"
    assert len(snapshots) == 3


def add_security_requests(path, token, owner, registration_mailer):
    start = int(time())
    email_verification.migrate_email_verification(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE brawliprout_accounts SET email=?, email_key=?, email_verified_at=? WHERE id=?",
                   (EMAIL, EMAIL, start - 60, owner))
    recovery = email_verification.PasswordResetVerification(path, registration_mailer, clock=lambda: start)
    recovery.deliver(recovery.prepare(EMAIL, context=accounts.new_token(), ip="192.0.2.1"))
    deletion = AccountDeletion(path, clock=lambda: start + 60)
    # Un autre administrateur autoriserait la demande, le code reste fictif.
    other = accounts.create_account(path, "AdminFictif", PASSWORD)
    set_admin(path, "AdminFictif", enabled=True)
    accounts.end_session(path, other)
    pending = deletion.start(token, PASSWORD, ip="192.0.2.1")
    deletion.security.deliver(pending, registration_mailer.send_account_deletion_code)
    security = AccountSecurity(path, clock=lambda: start + 120)
    change = security.start_email(token, "autre@example.org", PASSWORD, ip="192.0.2.1")
    security.deliver(change, lambda email, code: registration_mailer.send_account_email_code(email, code, previous=True))


class SimulatedDocker(backups.DockerVolume):
    """Exécute le flux de volumes du script sans moteur Docker ni accès réseau."""

    def __init__(self, directory, *, fail_check=False):
        super().__init__("brawliprout-test", "brawliprout-test_data", 10)
        self.directory = directory
        self.calls = []
        self.volumes = {}
        self.fail_check = fail_check

    def docker(self, *args, timeout=20, check=True):
        self.calls.append(args)
        if args[0] == "ps":
            return "a" * 12
        if args[0] == "inspect":
            if args[2] == "{{json .Mounts}}":
                return json.dumps([{"Type": "volume", "Destination": "/data", "Name": self.volume}])
            return "sha256:" + "a" * 64
        if args[:2] == ("volume", "create"):
            target = args[-1]
            assert target != self.volume and target not in self.volumes
            self.volumes[target] = next(arg.split("=", 1)[1] for arg in args if arg.startswith("brawliprout.restore.id="))
            (self.directory / target).mkdir()
            return target
        if args[:2] == ("volume", "inspect"):
            return self.volumes.get(args[-1], "")
        if args[:2] == ("volume", "rm"):
            del self.volumes[args[-1]]
            return args[-1]
        if args[:2] == ("rm", "-f"):
            return ""
        assert args[0] == "run" and "--network=none" in args and "--read-only" in args
        mounts = [dict(pair.split("=", 1) for pair in arg.split(",") if "=" in pair)
                  for arg in args if arg.startswith("type=")]
        target = next(item["source"] for item in mounts if item["target"] == "/data")
        assert target in self.volumes and target != self.volume
        final = self.directory / target / backups.SQLITE_NAME
        if len(mounts) == 2:
            assert "--cap-add=CHOWN" in args and args[args.index("--user") + 1] == "0:0"
            origin = next(item["source"] for item in mounts if item["target"] == "/snapshot")
            assert any(arg.endswith("target=/snapshot,readonly") for arg in args)
            backup_database(Path(origin) / backups.SQLITE_NAME, final)
        else:
            assert args[args.index("--user") + 1] == backups.APP_USER
            if self.fail_check:
                raise backups.BackupError("Vérification simulée en échec.", 69)
            verify_database(final)
        return ""


@pytest.mark.parametrize("quarantine", [False, True])
def test_restore_uses_a_new_volume_and_controls_restored_access(
    tmp_path, source_database, registration_mailer, client_factory, monkeypatch, quarantine,
):
    source, token, owner = source_database
    add_security_requests(source.path, token, owner, registration_mailer)
    root = tmp_path / "copies"
    archive = archive_one(root, source)
    engine = SimulatedDocker(tmp_path)
    volume = backups.restore_backup(root, archive, engine, min_free_bytes=1, quarantine=quarantine)
    assert volume.startswith(f"brawliprout-restore-{'production' if quarantine else 'test'}-")
    restored = tmp_path / volume / backups.SQLITE_NAME
    tables = ("brawliprout_sessions", "brawliprout_email_verifications", "brawliprout_account_email_changes",
              "brawliprout_account_deletions")
    for table in tables:
        assert read_database(source.path, f"SELECT COUNT(*) FROM {table}")[0][0] > 0
        assert read_database(restored, f"SELECT COUNT(*) FROM {table}") == [(0,)]
    assert read_database(source.path, "SELECT * FROM brawliprout_email_rate_events") == read_database(
        restored, "SELECT * FROM brawliprout_email_rate_events",
    )
    assert accounts.read_account(restored, token) is None and accounts.read_account(source.path, token)
    assert read_archive(restored, TAG) == read_archive(source.path, TAG)
    query = "SELECT * FROM ranked_profile_points ORDER BY player_tag, recorded_at"
    assert read_database(restored, query) == read_database(source.path, query)
    assert read_prestige_goals(restored, TAG, account_id=owner)[0].target_prestige == 2
    assert read_skin_collection(restored, TAG, account_id=owner)[29000002].declared
    assert read_database(restored, "SELECT trophies FROM account_trophy_points") == [(12345,)]
    assert not list(root.glob(".pending-*"))

    if quarantine:
        assert not accounts.authenticate(restored, USER, PASSWORD)
        assert not is_admin(restored, owner)
        assert accounts.read_primary_tags(restored) == set()
        assert read_database(restored, f"SELECT email, email_key, email_verified_at FROM brawliprout_accounts WHERE id={owner}") == [
            (None, None, None),
        ]
    else:
        assert is_admin(restored, owner)
        assert accounts.read_favorites(restored, owner) == [accounts.FavoritePlayer("#ABC", "Favori fictif")]
        client, requests = client_factory()
        monkeypatch.setattr(main.app.state.collector, "archive_path", restored)
        monkeypatch.setenv("BRAWL_API_TOKEN", " ")
        client.cookies.set(SESSION_COOKIE, token)
        assert client.get("/parametres", follow_redirects=False).status_code == 303
        client.cookies.clear()
        _login(client, name=USER)
        assert "Favori fictif" in client.get("/").text and client.get("/admin").status_code == 200
        assert "1 partie archivée" in client.get("/tableau-de-bord").text and not requests


def test_a_failed_volume_check_cleans_only_the_new_volume(tmp_path, source_database):
    source, _, _ = source_database
    root = tmp_path / "copies"
    archive = archive_one(root, source)
    engine = SimulatedDocker(tmp_path, fail_check=True)
    with pytest.raises(backups.BackupError, match="Vérification simulée"):
        backups.restore_backup(root, archive, engine, min_free_bytes=1)
    [removed] = [args[-1] for args in engine.calls if args[:2] == ("volume", "rm")]
    assert removed.startswith("brawliprout-restore-test-") and removed != engine.volume
    assert engine.volumes == {} and archive.is_file()


def test_production_candidate_requires_confirmation_before_any_storage_access(tmp_path, capsys):
    root = tmp_path / "copies-absentes"
    command = ["--root", str(root), "restore", str(tmp_path / "absente.sqlite3.gz"), "--production-candidate"]
    assert backups.main(command) == 2
    assert "exige la confirmation QUARANTAINE" in capsys.readouterr().err
    assert not root.exists()


def test_source_volume_mismatch_is_rejected_before_starting_a_container(tmp_path):
    engine = SimulatedDocker(tmp_path)
    docker = engine.docker

    def unrelated(*args, **kwargs):
        if args[:3] == ("inspect", "--format", "{{json .Mounts}}"):
            return json.dumps([{"Type": "volume", "Destination": "/data", "Name": "foreign_data"}])
        return docker(*args, **kwargs)

    engine.docker = unrelated
    with pytest.raises(backups.BackupError, match="diffère du volume source attendu"):
        engine.measure()
    assert not any(args[0] == "run" for args in engine.calls)
