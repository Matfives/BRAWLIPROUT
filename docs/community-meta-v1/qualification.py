"""Recette indépendante sur données synthétiques, avec les fixtures de tests/conftest.py."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from time import perf_counter

from app import accounts, community_meta as meta, map_center
from app.account_pages import SESSION_COOKIE
from app.battle_archive import save_battles


def test_volume(client_factory, archive_path, monkeypatch):
    client, calls = client_factory()
    monkeypatch.setenv("BRAWL_COMMUNITY_META_ENABLED", "1")
    token = accounts.create_account(archive_path, "OrionTest", "phrase-de-test-seulement")
    client.cookies.set(SESSION_COOKIE, token)
    assert accounts.save_primary_profile(archive_path, token, "#P0", "Orion")
    now = datetime.now(timezone.utc)
    events = [dict(mode=kind, map=name, id=15000007+i) for i, (kind, name) in enumerate((
        ("gemGrab", "Hard Rock Mine"), ("brawlBall", "Backyard Bowl"),
        ("heist", "Safe Zone"), ("knockout", "Belle’s Rock")))]
    rotations = [dict(event=event, startTime=(now-timedelta(hours=1)).isoformat(),
                      endTime=(now+timedelta(hours=1)).isoformat()) for event in events]
    map_center.save_cache(map_center.cache_path(archive_path),
                          dict(rows=rotations, updated=int(now.timestamp()), retry=0))
    for player in range(50):
        tag = f"#P{player}"
        entries = []
        for i in range(1000):
            when = now - timedelta(seconds=40*(i*50+player))
            event = events[i % len(events)]
            hero = (i // 4 + player) % 12
            team = [dict(tag=tag, brawler=dict(id=16000000+hero, trophies=1200)),
                    dict(tag="#A1"), dict(tag="#A2")]
            won = (i // 48 + player) % 10 < 8 - hero // 2
            entries.append(dict(battleTime=when.isoformat(), event=event,
                                battle=dict(type="ranked", mode=event["mode"],
                                            result="victory" if won else "defeat",
                                            teams=[team, [dict(tag=f"#B{n}") for n in range(3)]])))
        save_battles(archive_path, tag, entries)
    with closing(sqlite3.connect(archive_path)) as db:
        print(db.execute("EXPLAIN QUERY PLAN " + meta.READ_PAGE, ("", "z", "", 0, 50000, 512)).fetchall())
    start = perf_counter()
    snapshot = meta.cache.read(archive_path, now)
    print("Reconstruction (s)", round(perf_counter()-start, 3))
    assert meta.report(snapshot, "30")["games"] == 50000
    elapsed = []
    for i in range(100):
        start = perf_counter()
        result = meta.report(meta.cache.read(archive_path, now), "30", tag="#P0")
        elapsed.append(1000 * (perf_counter()-start))
    assert len(result["advice"]) == 3
    print("Rapport chaud médian (ms)", round(median(elapsed), 3))
    elapsed = []
    for i in range(20):
        start = perf_counter()
        page = client.get("/community-meta?period=30")
        elapsed.append(1000 * (perf_counter()-start))
        assert page.status_code == 200 and "cm-choices" in page.text
    print("HTTP local médian (ms)", round(median(elapsed), 2))
    if os.getenv("META_OUT"):
        out = Path(os.environ["META_OUT"])
        out.mkdir(exist_ok=True, parents=True)
        for name, query in (("stats", "?period=30"), ("empty", "?mode=absent"), ("visitor", "")):
            if name == "visitor":
                client.cookies.clear()
            (out / f"{name}.html").write_text(client.get("/community-meta"+query).text, encoding="utf-8")
    assert not calls
