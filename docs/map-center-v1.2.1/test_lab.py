"""Qualification sans réseau, sans application et sans base persistante."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from bench import fixture
from cycles import predict, verdict
from history import connect, observe


@pytest.fixture
def db(tmp_path):
    with closing(connect(tmp_path / "lab.db")) as db:
        yield db


def ingest(db, keys, era="a", offset=0):
    for i, key in enumerate(keys, offset):
        observe(db, [fixture(1, i*900, key)], i*900, era)


def latest(db):
    return db.execute("SELECT * FROM occurrence ORDER BY start DESC LIMIT 1").fetchone()


def test_repeated_and_corrected(db):
    row = fixture(1, 0, None, 3600)
    observe(db, [row, row], 0, "a")
    observe(db, [row], 900, "a")
    observe(db, [fixture(1, 0, None, 4500)], 1800, "a")
    observe(db, [fixture(1, 60, None, 4440)], 2700, "a")
    assert db.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM revision").fetchone()[0] == 2
    r = latest(db)
    assert (r["start"], r["end"], r["first_seen"], r["last_seen"]) == (60, 4500, 0, 2700)
    assert r["mode_id"] == 42 and r["source"] == "fixture"


def test_overlaps_and_modes(db):
    rows = [fixture(1, 0, 5), fixture(1, 0, 5, 1200), fixture(1, 0, 5, mode="other"),
            fixture(1, 60, 6), fixture(None, 0, 5)]
    observe(db, rows, 0, "a")
    observe(db, reversed(rows), 60, "a")
    assert db.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0] == 5
    assert predict(db, "a", None, 60) is None
    assert predict(db, "a", 1, 60) is None


def test_walk_forward(db):
    ingest(db, [1, 2, 3] * 2)
    assert predict(db, "a", 1, 4500) is None
    results = []
    for i, key in enumerate([1, 2, 3, 1, 9], 6):
        prior = predict(db, "a", 1, (i-1)*900)
        ingest(db, [key], offset=i)
        results.append(verdict(prior, latest(db)))
    assert results == ["insufficient", "correct", "correct", "correct", "incorrect"]
    assert prior.period == 3
    assert predict(db, "a", 1, 9000) is None


@pytest.mark.parametrize("change", ["season", "gap", "duration", "mode", "special", "missing"])
def test_breaks(db, change):
    ingest(db, [1, 2, 1, 2, 1])
    estimate = predict(db, "a", 1, 3600)
    assert estimate.period == 2
    t = 4500 if change != "gap" else 86400
    era = "b" if change == "season" else "a"
    row = fixture(2 if change == "missing" else 1, t, 2,
                  1800 if change == "duration" else 900, "other" if change == "mode" else "testMode")
    observe(db, [row], t, era, [1] if change == "special" else [])
    assert predict(db, era, 1, t) is None
    assert verdict(estimate, latest(db)) == (
        "invalidated" if change in {"season", "special"} else
        "unobserved" if change in {"gap", "missing"} else "incorrect")


def test_no_forecast_for_announced_successor(db):
    ingest(db, [1, 2, 1, 2, 1])
    assert predict(db, "a", 1, 3600)
    observe(db, [fixture(1, 4500, 3)], 3600, "a")
    assert predict(db, "a", 1, 3600) is None


def test_atomic_disk_failure_and_ordering(db):
    ingest(db, [1])
    with pytest.raises(ValueError):
        observe(db, [fixture(1, 900, 2)], -1, "a")
    db.execute("PRAGMA max_page_count=5")
    with pytest.raises(sqlite3.OperationalError, match="full"):
        observe(db, [fixture(i, 900, i) for i in range(500)], 900, "a")
    assert latest(db)["start"] == 0
    assert db.execute("SELECT last_seen FROM coverage").fetchone()[0] == 0
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_concurrent_replays(db, tmp_path):
    def replay(_):
        with closing(connect(tmp_path / "lab.db")) as writer:
            ingest(writer, [5])
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(replay, range(16)))
    assert db.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0] == 1
