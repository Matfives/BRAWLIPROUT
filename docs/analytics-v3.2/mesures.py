"""Charge reproductible en SQLite temporaire. Pas d’accès réseau ou à une base de joueur."""
from contextlib import closing
from datetime import timedelta
import sqlite3
from statistics import median
from time import perf_counter

from app.battle_archive import save_battles
from app.club_stats import report
from app.dashboard import read_day
from app.ranked_stats import RankedFilters, read_ranked_report
from app.trophy_history import SCHEMA
from test_daily_rush import DAY, HOUR, NOW, TAG, battle, points, profiles, sample


def test_charge(archive_path, monkeypatch):
    club = sample(30)
    club["members"][0]["tag"] = TAG
    tags = [m["tag"] for m in club["members"]]
    monkeypatch.setattr("app.club_stats.individual_tags", lambda _: set(tags))
    times = [DAY.start + timedelta(minutes=10*i) for i in range(-1850, 150)]
    items = [battle(t, ranked=i%2 == 0) for i, t in enumerate(times)]
    for tag in tags:
        save_battles(archive_path, tag, items)
        profiles(archive_path, tag, [(2, 3000, 1), (12, 3090, 1)])
    with closing(sqlite3.connect(archive_path)) as db, db:
        for stmt in SCHEMA:
            db.execute(stmt)
        for tag in tags:
            points(db, tag, [(i, 20000+i) for i in range(-975, 25)])
        for k in range(10):
            points(db, TAG, [(i, 1000+i) for i in range(-975, 25)], (16000000+k, "Test"))
    snapshots = [(club, DAY.start+i*HOUR) for i in range(25)]
    def board():
        assert read_day(archive_path, TAG, DAY, overview=True)["results"].total == 150
    def ranked():
        assert read_ranked_report(archive_path, TAG, RankedFilters(period=DAY.key), day=DAY).totals.total == 75
    def members():
        data = report(archive_path, club, snapshots, DAY.key, now=NOW, day=DAY)
        assert data["games"] == 4500 and len(data["rush"]["delta"]) == 30
    for func in (board, ranked, members):
        func()
        ms = []
        for _ in range(20):
            start = perf_counter()
            func()
            ms.append((perf_counter() - start) * 1000)
        print(f"{func.__name__} · médiane {median(ms):.1f} ms · p95 {sorted(ms)[18]:.1f} ms")
