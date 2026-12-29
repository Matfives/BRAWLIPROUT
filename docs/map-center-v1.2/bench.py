"""Mesure reproductible sur une archive fictive, sans réseau."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from app.battle_archive import save_battles
from app.map_center import cache_path, view
from demo import configure, seed
from prototype import PERIODS, report

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
MAP = 15000007


def item(days, key, result, kind="ranked", mode="soloShowdown", rank=None, second=0, name="Même nom"):
    end = NOW - timedelta(days=days, seconds=second)
    return dict(battleTime=end.isoformat(), event=dict(id=key, mode=mode, map=name),
                battle=dict(type=kind, result=result, rank=rank, trophyChange=1,
                            players=[dict(tag="#FIXTURE", brawler=dict(id=16000000, name="SHELLY"))]))


def timed(label, call, repetitions=30):
    times = []
    for _ in range(repetitions):
        start = perf_counter()
        call()
        times.append((perf_counter() - start) * 1000)
    print(f"{label} | médiane {median(times):.2f} ms | p95 {quantiles(times, n=20)[18]:.2f} ms")


with TemporaryDirectory() as folder:
    db = configure(folder)
    seed(db)
    from app.main import app

    fixtures = [
        item(1, MAP, "defeat", rank=1, name="Ancien nom"), item(3, MAP, "victory", rank=10),
        item(10, MAP, "victory"), item(31, MAP, "draw", mode="gemGrab"),
        item(35, MAP, "victory", kind="teamRanked", mode="gemGrab"),
        item(95, MAP, "defeat", mode="gemGrab"), item(4, MAP + 1, "victory", rank=1),
        item(5, None, "victory", rank=1), item(7, MAP, "victory", mode="duoShowdown"),
    ]
    save_battles(db, "#FIXTURE", fixtures)
    save_battles(db, "#OTHER", [item(2, MAP, "victory", rank=1)])
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM battles").fetchone()[0] == 10
    for period, length in zip(PERIODS, [2, 3, 3, 3]):
        stats = report(db, "#FIXTURE", "soloShowdown", MAP, period, "trophies", NOW)
        assert stats["results"].total == length
        assert stats["results"].winrate == 50 and not stats["truncated"]
        assert stats["results"].unknown == length - 2
        assert len(stats["recent"]) == length and stats["brawlers"]["16000000"][1].total == length
    trophies = report(db, "#FIXTURE", "gemGrab", MAP, "all", "trophies", NOW)["results"]
    ranked = report(db, "#FIXTURE", "gemGrab", MAP, "all", "ranked", NOW)["results"]
    assert (trophies.draws, trophies.defeats, trophies.total) == (1, 1, 2)
    assert ranked.victories == ranked.total == 1

    save_battles(db, "#FIXTURE", [item(100, MAP + 1, "defeat", second=i) for i in range(10_000)])
    stats = report(db, "#FIXTURE", "soloShowdown", MAP, "all", "trophies", NOW)
    print("EXPLAIN QUERY PLAN:", *stats["plan"])
    assert stats["examined"] == 2000 and stats["truncated"]
    assert all("SCAN " not in line and "TEMP B-TREE" not in line for line in stats["plan"])
    print("Couverture fixture et séparation trophées/classé vérifiées sur 10 010 parties.")
    for period in PERIODS:
        timed(f"Prototype {period}", lambda: report(db, "#FIXTURE", "soloShowdown", MAP, period, "trophies", NOW))

    def get(path):
        assert client.get(path).status_code == 200

    client = TestClient(app)
    now = datetime.now(timezone.utc).timestamp()
    timed("Lecture locale de l’instantané", lambda: view(cache_path(db), now))
    timed("Rendu HTTP des rotations", lambda: get("/map-center"))
    timed("Rendu HTTP de la fiche", lambda: get("/map-center/cartes/gemGrab-15000007"))
