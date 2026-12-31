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
from test_clubs import PASSWORD, sample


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


def test_backup_gate(archive_path, tmp_path, collector_factory, monkeypatch):
    from app.battle_archive import save_battles
    from app.club_rankings import run
    from app.sqlite_backup import InvalidBackup, backup_database, verify_database

    collector, calls = collector_factory()
    monkeypatch.setenv("BRAWL_CLUB_RANK_ENABLED", "1")
    asyncio.run(asyncio.wait_for(run(collector.clubs), timeout=2))
    assert not calls
    accounts.create_account(archive_path, "Capitaine", PASSWORD)
    save_battles(archive_path, "#ABC0", [])
    verify_database(archive_path, quarantine=True)
    save(archive_path, "FR", 123, "ok", [("#ABC", 1, 1500000)])
    copy = tmp_path / "clubs.sqlite3"
    backup_database(archive_path, copy)
    verify_database(copy)
    with closing(sqlite3.connect(copy)) as db:
        assert db.execute("SELECT * FROM club_rank_points").fetchone() == ("#ABC", "FR", 123, 1, 1500000)
    # À remplacer par un aller-retour en quarantaine après validation du schéma.
    with pytest.raises(InvalidBackup, match="non reconnue"):
        verify_database(copy, quarantine=True)
