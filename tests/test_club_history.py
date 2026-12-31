import asyncio
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app import accounts
from app.club_history import movements, standings
from app.club_rankings import cycle, save
from app.clubs import change, snapshot, utcnow
from app import rotation_history
from app.sqlite_backup import (
    CLUB_RANK_SCHEMA, InvalidBackup, backup_database, prepare_restored_database,
    verify_database, verify_rotations,
)
from scripts import brawliprout_backup as backups
from test_automated_backup import PLAN, WHEN, read_database, source_database
from test_clubs import PASSWORD, sample
from test_encrypted_backup import age_keys, sealed_bundle
from test_rotation_history import populate


def test_roster_history():
    now = utcnow()
    first, second = sample(2), sample(3)
    second["members"][0]["role"] = "senior"
    points = [(c, now + timedelta(hours=i)) for i, c in enumerate(
        [first, second, first, first, second])]
    data = movements(points, "#ABC", 60, now)
    assert data["tenure"]["#ABC0"] == (None, now)
    assert data["tenure"]["#ABC2"] == (points[3][1], points[4][1])
    assert [e[3] for e in data["movements"]].count("Retour") == 1
    assert next(e for e in data["movements"] if e[3] == "Départ confirmé")[:2] == (points[1][1], points[2][1])
    assert data["movements"][-1][3] == "Changement de rôle"
    gap = [(first, now), (second, now + timedelta(hours=2))]
    assert not movements(gap, "#ABC", 60, now)["movements"]
    gap.insert(1, (dict(first, memberCount=3), now + timedelta(hours=1)))
    assert not movements(gap, "#ABC", 60, now)["movements"]


def test_records_midnight_and_gaps():
    now = datetime(2026, 6, 2, 22, 40, tzinfo=timezone.utc)
    rows = [(now.timestamp() - m * 60, "ok", rank)
            for m, rank in [(10080, 50), (60, None), (40, 100), (20, 7), (0, 7)]]
    data = standings(rows, now, 30, timedelta(minutes=45))
    assert data["record"] == (7, now - timedelta(minutes=20))
    assert (data["today"], data["week"]) == (93, 43)
    assert [e[2] for e in data["passages"]] == [[10, 50], [100, 200]]
    for state, label in [("ok", "absent"), ("invalid", "missing"), ("error", "error")]:
        assert standings([(now.timestamp(), state, None)], now, 7, timedelta(hours=1))["state"] == label
    assert standings(rows, now + timedelta(hours=2), 7, timedelta(hours=1))["state"] == "missing"


@pytest.mark.parametrize("mode", ["ok", "duplicate", "429", "503", "short"])
def test_shared_collection(collector_factory, archive_path, mode):
    def handler(req):
        if mode.isdigit():
            return httpx.Response(int(mode), headers={"Retry-After": "100"})
        offset = 100 if req.url.params.get("after") == "A+B" and mode != "duplicate" else 0
        items = [dict(tag=f"#TAG{i}", rank=i, trophies=777) for i in range(offset+1, offset+101)]
        return httpx.Response(200, json=dict(items=items, paging={"cursors": {} if mode == "short" else {"after":"A+B"}}))
    collector, calls = collector_factory(handler)
    asyncio.run(cycle(collector.clubs))
    asyncio.run(cycle(collector.clubs))
    with closing(sqlite3.connect(archive_path)) as db:
        states = dict(db.execute("SELECT zone,state FROM club_rank_runs"))
        assert db.execute("SELECT count(*) FROM club_rank_points").fetchone()[0] == (400 if mode == "ok" else 0)
    if mode == "429":
        assert len(calls) == 1 and collector.api_pause.remaining() > 0
        assert states == {"FR": "error", "global": "paused"}
    elif mode == "ok":
        assert len(calls) == 4 and calls[2].url.path.endswith("/global/clubs")
        assert states == {"FR": "ok", "global": "ok"}
    else:
        assert set(states.values()) == ({"error"} if mode == "503" else {"invalid"})


def test_local_views(archive_path, client_factory):
    client, calls = client_factory()
    assert client.get("/clubs/XYZ?history=30").status_code == 200 and not calls
    now = utcnow().replace(microsecond=0)
    token = accounts.create_account(archive_path, "Capitaine", PASSWORD)
    first = now - timedelta(hours=12)
    change(archive_path, token, "#ABC", "follow", (sample(4), first))
    with closing(sqlite3.connect(archive_path)) as db, db:
        for i in range(1, 13):
            club = sample(4 if i in (6, 7) else 5)
            if i >= 10:
                club["members"][2]["role"] = "senior"
            snapshot(db, club, first + timedelta(hours=i))
    for i, rank in enumerate([52, 48, 36, 39, 27, 21, 24, 16, 11, 8, 10, 7, 6]):
        for zone, value in [("FR", rank), ("global", rank * 3 + 14)]:
            save(archive_path, zone, int((now - timedelta(minutes=30*(12-i))).timestamp()), "ok", [("#ABC", value, 12345)])
    for name in ("classe", "absent"):
        if name == "absent":
            for zone in ("FR", "global"):
                save(archive_path, zone, int(now.timestamp()) + 1, "ok", [])
        page = client.get("/clubs/ABC?history=7")
        assert page.status_code == 200 and not calls
        assert ("#6" if name == "classe" else "Hors Top 200") in page.text
        assert "Membre depuis au moins le" in page.text and "Retour" in page.text
        if os.getenv("CLUB_OUT"):
            Path(os.environ["CLUB_OUT"], name + ".html").write_text(page.text, encoding="utf8")


def add_rankings(path):
    save(path, "FR", 123, "ok", [("#ABC", 1, 1500000), ("#XYZ", 2, 1490000)])
    save(path, "global", 123, "ok", [("#ABC", 7, 1500000)])
    save(path, "FR", 456, "error", [])


@pytest.mark.parametrize("has_rankings", [False, True])
@pytest.mark.parametrize("rotations", [False, True])
def test_encrypted_quarantine_round_trip(tmp_path, source_database, age_keys, has_rankings, rotations):
    source, session, _ = source_database
    if has_rankings:
        add_rankings(source.path)
    if rotations:
        original = rotation_history.history_path(source.path)
        with closing(rotation_history.connect(original)) as db:
            populate(db)

        def copy_rotations(output):
            backup_database(original, output)
            return True

        source.snapshot_rotations = copy_rotations

    identity, recipient = age_keys[0]
    root = tmp_path / "archives"
    [plain] = backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN, age_recipient=recipient)
    sealed = sealed_bundle(root, plain)
    sealed.verify_digest()
    recovered = backups.recover_backup(sealed.archive, identity, tmp_path / "recovery", reserve=1, timeout=30)
    # recover_backup neutralise déjà les accès. Vérifier aussi la seconde préparation
    # effectuée par restore_backup avant le transfert sur un volume vide.
    class EmptyVolume:
        def restore(self, snapshot, *, quarantine, min_free_bytes):
            assert quarantine and min_free_bytes == 1
            directory = tmp_path / "isolated"
            directory.mkdir()
            for name in (backups.SQLITE_NAME, backups.ROTATIONS):
                if snapshot.with_name(name).exists():
                    backup_database(snapshot.with_name(name), directory / name)
            return directory

    volume = backups.restore_backup(root, recovered, EmptyVolume(), min_free_bytes=1, quarantine=True)
    restored = volume / backups.SQLITE_NAME
    verify_database(restored, quarantine=True)
    assert accounts.read_account(source.path, session) and not accounts.read_account(restored, session)
    assert read_database(restored, "SELECT favorite,tracking FROM club_preferences") == [(1, 0)]
    assert read_database(source.path, "SELECT favorite,tracking FROM club_preferences") == [(1, 1)]
    for table in CLUB_RANK_SCHEMA:
        if has_rankings:
            query = f"SELECT * FROM {table} ORDER BY 1,2,3"
            assert read_database(restored, query) == read_database(source.path, query)
        else:
            assert not read_database(restored, f"PRAGMA table_info({table})")
    other = volume / backups.ROTATIONS
    assert other.exists() == rotations
    if rotations:
        verify_rotations(other)
        for table in ("occurrence", "revision", "coverage"):
            query = f"SELECT * FROM {table} ORDER BY 1,2"
            assert read_database(other, query) == read_database(original, query)


@pytest.mark.parametrize("ddl", [
    "DROP TABLE club_rank_runs",
    "DROP TABLE club_rank_points",
    "ALTER TABLE club_rank_runs ADD COLUMN extra TEXT",
    "ALTER TABLE club_rank_points ADD COLUMN extra TEXT",
    "DROP TABLE club_rank_runs; CREATE VIEW club_rank_runs AS SELECT 1",
    "DROP TABLE club_rank_points; " + CLUB_RANK_SCHEMA["club_rank_points"].replace("rank INTEGER", "rank TEXT"),
    "DROP TABLE club_rank_points; " + CLUB_RANK_SCHEMA["club_rank_points"].replace("tag, zone", "zone, tag"),
    "DROP TABLE club_rank_runs; " + CLUB_RANK_SCHEMA["club_rank_runs"].replace(" WITHOUT ROWID", ""),
    "DROP TABLE club_rank_runs; " + CLUB_RANK_SCHEMA["club_rank_runs"].replace("state TEXT NOT NULL", "state TEXT"),
])
def test_invalid_rank_schema_fails_before_changes(source_database, ddl):
    source, session, _ = source_database
    add_rankings(source.path)
    with closing(sqlite3.connect(source.path)) as db, db:
        db.executescript(ddl)
    with pytest.raises(InvalidBackup):
        verify_database(source.path)
    with pytest.raises(InvalidBackup):
        prepare_restored_database(source.path, quarantine=True)
    assert accounts.read_account(source.path, session)


def test_scheduler_checks_quarantine_and_live_schema(collector_factory, monkeypatch, archive_path):
    from app import club_rankings, sqlite_backup

    collector, calls = collector_factory()
    club_rankings.check_restore_support()
    with monkeypatch.context() as patch:
        patch.setattr(sqlite_backup, "APPLICATION_TABLES", sqlite_backup.APPLICATION_TABLES - {"club_rank_runs"})
        with pytest.raises(InvalidBackup):
            club_rankings.check_restore_support()
    with closing(sqlite3.connect(archive_path)) as db:
        db.execute(CLUB_RANK_SCHEMA["club_rank_runs"])
    with pytest.raises(InvalidBackup):
        asyncio.run(cycle(collector.clubs))
    assert not calls
    assert not read_database(archive_path, "PRAGMA table_info(club_rank_points)")
