import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from threading import Barrier

import pytest

from app import accounts, retention, stream_policy
from app.admin_access import set_admin
from app.battle_archive import read_archive, save_battles
from app.retention import DAY, account_decision, anniversary, archive_due, maintain_streams, report
from app.sqlite_backup import InvalidBackup, backup_database, prepare_restored_database
from app.stream_engine import transaction
from test_admin_analytics import PASSWORD, sign_in

AT = int(datetime(2024, 2, 29, 10, tzinfo=timezone.utc).timestamp())
DUE = anniversary(AT)
TAG = "#JOU123"


def test_notice_is_not_repeated_and_late_mail_never_shortens_delay():
    flags = dict(admin=False, connected=False, verified=True)
    assert DUE == int(datetime(2025, 2, 28, 10, tzinfo=timezone.utc).timestamp())
    assert account_decision(DUE - 30 * DAY - 1, AT, **flags) == "keep"
    assert account_decision(DUE - 30 * DAY, AT, **flags) == "warn"
    assert account_decision(DUE, AT, reserved=True, **flags) == "review"
    sent = DUE - 10 * DAY
    assert account_decision(DUE, AT, reserved=True, notified=sent, **flags) == "waiting"
    later = sent + 30 * DAY
    assert account_decision(later, AT, reserved=True, notified=sent, **flags) == "eligible"
    assert account_decision(later, later - DAY, reserved=True, notified=sent, **flags) == "keep"
    for change in ({"admin": True}, {"connected": True}, {"verified": False}):
        assert account_decision(later, AT, reserved=True, notified=sent, **(flags | change)) not in ("eligible", "warn")
    for date in (None, 0, -1, "invalid", later + 1):
        assert account_decision(later, date, **flags) == "unknown"
        assert not archive_due(later, date, tracked=False)
    assert not archive_due(anniversary(AT, 2) - 1, AT, tracked=False)
    assert not archive_due(anniversary(AT, 2), AT, tracked=True)
    assert archive_due(anniversary(AT, 2), AT, tracked=False)


def test_private_simulation_preserves_unknown_and_shared(client_factory, archive_path, battlelog):
    client, calls = client_factory()
    assert client.get("/admin/retention", follow_redirects=False).status_code == 303
    one = sign_in(client, archive_path, "Admin")
    two = accounts.create_account(archive_path, "Second", PASSWORD)
    assert client.get("/admin/retention").status_code == 403
    set_admin(archive_path, "Admin", enabled=True)
    for token in (one, two):
        accounts.save_primary_profile(archive_path, token, TAG, "Profil")
    save_battles(archive_path, TAG, battlelog["items"])
    with transaction(archive_path) as db:
        db.execute("UPDATE brawliprout_accounts SET created_at=NULL")
        db.execute("DELETE FROM retention_accounts")
    before = archive_path.read_bytes()
    info = report(archive_path, DUE)
    assert info["accounts"] == 2 and info["admins"] == info["shared"] == 1
    assert info["undated"] == 2 and before == archive_path.read_bytes()
    page = client.get("/admin/retention")
    assert page.status_code == 200 and "Simulation de conservation" in page.text
    dashboard = page.text.split('class="admin-dashboard"', 1)[1].split("</section>", 1)[0]
    assert "Second" not in page.text and TAG not in dashboard and not calls
    assert page.headers["cache-control"] == "no-store"


def seed(path, battlelog):
    token = accounts.create_account(path, "Diane", PASSWORD)
    owner = accounts.read_account(path, token).id
    save_battles(path, TAG, battlelog["items"])
    with transaction(path) as db:
        stream_policy.migrate(db)
        for end in [AT] * 26 + [DUE]:
            db.execute("""INSERT INTO stream_sessions(account_id,player_tag,started_at,expires_at,ended_at,reason,state_json)
                VALUES(?,?,?,?,?,'stop','{}')""", (owner, TAG, end-100, end+100, end))
        db.execute("""INSERT INTO stream_sessions(account_id,player_tag,started_at,expires_at,active,state_json)
            VALUES(?,?,?,?,1,'{}')""", (owner, TAG, DUE, DUE+100))
    return token


def test_single_batch_and_quarantine(archive_path, battlelog, monkeypatch, tmp_path):
    seed(archive_path, battlelog)
    monkeypatch.setattr(retention, "time", lambda: DUE)
    monkeypatch.delenv("BRAWL_RETENTION_MODE", raising=False)
    before = archive_path.read_bytes()
    assert maintain_streams(archive_path) == 25
    with pytest.raises(PermissionError):
        maintain_streams(archive_path, apply=True)
    assert before == archive_path.read_bytes()
    monkeypatch.setenv("BRAWL_RETENTION_MODE", "streams")
    assert maintain_streams(archive_path, apply=True) == 25
    assert maintain_streams(archive_path) == 1
    with closing(sqlite3.connect(archive_path)) as db:
        assert db.execute("SELECT COUNT(*),SUM(active) FROM stream_sessions").fetchone() == (3, 1)
    copy = tmp_path / "copy.sqlite3"
    backup_database(archive_path, copy)
    prepare_restored_database(copy, quarantine=True)
    with closing(sqlite3.connect(copy)) as db:
        assert not db.execute("SELECT 1 FROM stream_sessions WHERE active=1").fetchone()
    with transaction(archive_path) as db:
        db.execute("CREATE TRIGGER unexpected AFTER DELETE ON stream_sessions BEGIN DELETE FROM battles; END")
    with pytest.raises(InvalidBackup):
        maintain_streams(archive_path, apply=True)
    assert read_archive(archive_path, TAG)[0] > 0


def test_parallel_collection_login_and_limited_maintenance(archive_path, battlelog, monkeypatch):
    seed(archive_path, battlelog)
    monkeypatch.setattr(retention, "time", lambda: DUE)
    monkeypatch.setenv("BRAWL_RETENTION_MODE", "streams")
    start = Barrier(3)

    def call(fn, *args, **kwargs):
        start.wait(timeout=10)
        return fn(*args, **kwargs)

    with ThreadPoolExecutor(max_workers=3) as pool:
        login = pool.submit(call, accounts.authenticate, archive_path, "Diane", PASSWORD)
        collect = pool.submit(call, save_battles, archive_path, "#SECONDTAG", battlelog["items"])
        purge = pool.submit(call, maintain_streams, archive_path, apply=True)
        assert purge.result() == 25
        assert collect.result() > 0 and accounts.read_account(archive_path, login.result())
    assert read_archive(archive_path, TAG)[0] > 0
    assert report(archive_path, DUE)["connected"] == 1


def inactive(path, monkeypatch):
    from app.email_verification import migrate_email_verification

    monkeypatch.setattr(accounts, "time", lambda: AT)
    token = accounts.create_account(path, "Nora", PASSWORD)
    accounts.save_primary_profile(path, token, TAG, "Profil")
    migrate_email_verification(path)
    with transaction(path) as db:
        db.execute("""UPDATE brawliprout_accounts SET email='nora@example.org', email_key='nora@example.org',
                    email_verified_at=? WHERE username='Nora'""", (AT,))
    monkeypatch.setattr(retention, "time", lambda: DUE)
    monkeypatch.setattr(accounts, "time", lambda: DUE)
    monkeypatch.setenv("BRAWL_RETENTION_MODE", "warn")


def test_reservation_and_login_during_delivery(archive_path, monkeypatch):
    from threading import Event

    inactive(archive_path, monkeypatch)
    sending, resume = Event(), Event()

    class Sender:
        def send_inactivity_notice(self, address, key):
            assert address == "nora@example.org" and key
            sending.set()
            assert resume.wait(10)

    assert report(archive_path, DUE)["warn"] == 1
    with ThreadPoolExecutor(max_workers=2) as pool:
        delivery = pool.submit(retention.notify_one, archive_path, Sender())
        assert sending.wait(10)
        try:
            assert retention.notify_one(archive_path, Sender()) == 0
            assert report(archive_path, DUE)["review"] == 1
            assert accounts.authenticate(archive_path, "Nora", PASSWORD)
        finally:
            resume.set()
        assert delivery.result() == 0
    monkeypatch.setenv("BRAWL_RETENTION_MODE", "accounts")
    monkeypatch.setattr(retention, "time", lambda: DUE + 40 * DAY)
    assert retention.remove_one(archive_path) == 0
    with transaction(archive_path) as db:
        assert tuple(db.execute("SELECT activity_at,notice_key,notified_at FROM retention_accounts").fetchone()) == (
            DUE, None, None)


def test_failed_notice_never_deletes_or_retries(archive_path, monkeypatch):
    inactive(archive_path, monkeypatch)

    class Uncertain:
        def send_inactivity_notice(self, address, key):
            raise TimeoutError()

    with pytest.raises(TimeoutError):
        retention.notify_one(archive_path, Uncertain())
    assert retention.notify_one(archive_path, Uncertain()) == 0
    monkeypatch.setenv("BRAWL_RETENTION_MODE", "accounts")
    monkeypatch.setattr(retention, "time", lambda: DUE + 31 * DAY)
    assert retention.remove_one(archive_path) == 0


@pytest.mark.parametrize("cancel", ["admin", "login", "none"])
def test_account_recheck_before_deletion_and_shared_history(archive_path, monkeypatch, battlelog, cancel):
    from unittest.mock import Mock

    inactive(archive_path, monkeypatch)
    save_battles(archive_path, TAG, battlelog["items"])
    two = accounts.create_account(archive_path, "Ami", PASSWORD)
    accounts.save_primary_profile(archive_path, two, TAG, "Profil")
    sender = Mock()
    assert retention.notify_one(archive_path, sender) == 1
    assert retention.notify_one(archive_path, sender) == 0
    sender.send_inactivity_notice.assert_called_once()
    monkeypatch.setenv("BRAWL_RETENTION_MODE", "accounts")
    assert retention.remove_one(archive_path) == 0
    later = DUE + 30 * DAY
    monkeypatch.setattr(retention, "time", lambda: later)
    monkeypatch.setattr(accounts, "time", lambda: later)
    assert report(archive_path, later)["eligible"] == 1
    if cancel == "admin":
        set_admin(archive_path, "Nora", enabled=True)
    if cancel == "login":
        assert accounts.authenticate(archive_path, "Nora", PASSWORD)
    assert retention.remove_one(archive_path) == int(cancel == "none")
    with transaction(archive_path) as db:
        assert db.execute("SELECT COUNT(*) FROM brawliprout_accounts").fetchone()[0] == (1 if cancel == "none" else 2)
        assert db.execute("SELECT stopped_at FROM retention_players WHERE player_tag=?", (TAG,)).fetchone()[0] is None
        assert db.execute("SELECT COUNT(*) FROM retention_accounts").fetchone()[0] == (1 if cancel == "none" else 2)
    assert read_archive(archive_path, TAG)[0] > 0


def test_history_stops_only_after_last_follower_and_protects_recent_rows(archive_path, monkeypatch, battlelog):
    from app.ranked_history import save_ranked_profile
    from app.trophy_history import save_trophy_points

    monkeypatch.setattr(accounts, "time", lambda: AT)
    users = [accounts.create_account(archive_path, name, PASSWORD) for name in ("UnA", "DeuxB")]
    for token in users:
        assert accounts.save_primary_profile(archive_path, token, TAG, "Profil")
    save_battles(archive_path, TAG, battlelog["items"])
    save_trophy_points(archive_path, TAG, {"trophies": 8})
    save_ranked_profile(archive_path, TAG, {"rankedElo": 750}, datetime.fromtimestamp(AT, timezone.utc))
    with transaction(archive_path) as db:
        db.execute("UPDATE battles SET archived_at=?", (AT,))
        db.execute("UPDATE account_trophy_points SET recorded_at='date inconnue'")
        db.execute("UPDATE battles SET archived_at=NULL WHERE rowid=(SELECT min(rowid) FROM battles)")
    future = anniversary(AT, 2)
    monkeypatch.setattr(retention, "time", lambda: future)
    monkeypatch.setenv("BRAWL_RETENTION_MODE", "history")
    assert accounts.save_primary_profile(archive_path, users[0], "#OTHER", "Autre", expected_tag=TAG)
    assert retention.remove_history(archive_path) == 0
    assert accounts.save_primary_profile(archive_path, users[1], "#OTHER", "Autre", expected_tag=TAG)
    with monkeypatch.context() as patch:
        patch.setenv("BRAWL_PLAYER_TAG", TAG)
        assert retention.remove_history(archive_path) == 0
    assert report(archive_path, future)["stopped"] == 1
    assert 0 < retention.remove_history(archive_path) <= 25
    with transaction(archive_path) as db:
        assert db.execute("SELECT COUNT(*) FROM battles WHERE archived_at IS NULL").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM account_trophy_points").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM ranked_profile_points").fetchone()[0] == 0


def test_legacy_partial_altered_and_restored_schema(archive_path, tmp_path, battlelog):
    from app.sqlite_backup import verify_database
    from app.retention_state import ensure

    seed(archive_path, battlelog)
    with transaction(archive_path) as db:
        db.execute("DROP TABLE retention_players")
    with pytest.raises(InvalidBackup):
        verify_database(archive_path)
    with transaction(archive_path) as db:
        db.execute("DROP TABLE retention_accounts")
    verify_database(archive_path, quarantine=True)
    assert report(archive_path, DUE)["undated"] == 1
    with pytest.raises(RuntimeError):
        with transaction(archive_path) as db:
            ensure(db)
            raise RuntimeError("annulation")
    with transaction(archive_path) as db:
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name LIKE 'retention_%'").fetchone()
        ensure(db)
        db.execute("INSERT INTO retention_accounts VALUES(1,?,?,?)", (AT, "fixture", DUE))
        db.execute("INSERT INTO retention_players VALUES(?,?)", (TAG, AT))
    for quarantine in (True, False):
        dest = tmp_path / f"copy-{quarantine}.sqlite3"
        backup_database(archive_path, dest)
        prepare_restored_database(dest, quarantine=quarantine)
        with transaction(dest) as db:
            for table in ("retention_accounts", "retention_players"):
                assert not db.execute(f"SELECT 1 FROM {table}").fetchone()
            assert db.execute("SELECT COUNT(*) FROM battles").fetchone()[0]
    with transaction(archive_path) as db:
        db.execute("ALTER TABLE retention_players ADD COLUMN unwanted TEXT")
    with pytest.raises(InvalidBackup):
        verify_database(archive_path, quarantine=True)


def test_startup_observes_legacy_following_without_backdating_accounts(archive_path, monkeypatch):
    from app import retention_state

    inactive(archive_path, monkeypatch)
    with transaction(archive_path) as db:
        db.execute("DROP TABLE retention_players")
        db.execute("DROP TABLE retention_accounts")
    monkeypatch.setattr(retention_state, "time", lambda: AT)
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "OLD")
    retention_state.observe_following(archive_path)
    assert report(archive_path, DUE)["undated"] == 1
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "")
    retention_state.observe_following(archive_path)
    monkeypatch.setattr(retention_state, "time", lambda: DUE)
    retention_state.observe_following(archive_path)
    with transaction(archive_path) as db:
        assert dict(db.execute("SELECT * FROM retention_players")) == {TAG: None, "#OLD": AT}
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "OLD")
    retention_state.observe_following(archive_path)
    assert report(archive_path, anniversary(AT, 2))["stopped"] == 0
