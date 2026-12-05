import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from app.battle_archive import save_battles
from app.trophy_history import SCHEMA, BrawlerProgress, read_brawler_progress

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
PLAYER = "#2ABC123"
COLT = 16000001
SHELLY = 16000000
SPIKE = 16000005


def seed(path, points):
    with closing(sqlite3.connect(path)) as connection, connection:
        for statement in SCHEMA:
            connection.execute(statement)
        connection.executemany(
            """
            INSERT INTO brawler_trophy_points (player_tag, brawler_id, recorded_at, trophies, prestige)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (tag, brawler, (NOW - timedelta(days=age)).isoformat(timespec="microseconds"), trophies, prestige)
                for tag, brawler, age, trophies, prestige in points
            ],
        )


def test_uses_latest_point_at_or_before_seven_days_for_each_id(archive_path):
    seed(archive_path, [
        (PLAYER, COLT, 1, 540, 0),
        (PLAYER, SHELLY, 12, 444, 0),
        (PLAYER, COLT, 20, 400, 0),
        (PLAYER, COLT, 6, 520, 0),
        (PLAYER, COLT, 7, 510, 0),
        (PLAYER, COLT, 9, 450, 0),
        (PLAYER, SHELLY, 3, 430, 0),
        ("#OTHER", COLT, 0, 999, 0),
        ("#OTHER", SPIKE, 7, 999, 0),
    ])

    assert read_brawler_progress(archive_path, " 2abc123 ", now=NOW) == {
        COLT: BrawlerProgress(delta=30),
        SHELLY: BrawlerProgress(delta=-14),
    }


def test_short_history_uses_first_date_and_keeps_real_zero(archive_path):
    seed(archive_path, [
        (PLAYER, COLT, 4, 800, None),
        (PLAYER, COLT, 2, 810, None),
        (PLAYER, COLT, 1, 824, None),
        (PLAYER, SHELLY, 2, 0, None),
        (PLAYER, SHELLY, 0, 0, 0),
        (PLAYER, SPIKE, 2, 700, 1),
    ])

    assert read_brawler_progress(archive_path, PLAYER, now=NOW) == {
        COLT: BrawlerProgress(delta=24, since=NOW - timedelta(days=4)),
        SHELLY: BrawlerProgress(delta=0, since=NOW - timedelta(days=2)),
        SPIKE: BrawlerProgress(),
    }


def test_inactivity_reports_zero_since_last_week(archive_path):
    seed(archive_path, [(PLAYER, COLT, 14, 800, 0), (PLAYER, COLT, 9, 820, 0)])
    assert read_brawler_progress(archive_path, PLAYER, now=NOW)[COLT] == BrawlerProgress(delta=0)


def test_reset_is_reported_even_after_the_trophy_counter_recovers(archive_path):
    seed(archive_path, [
        (PLAYER, COLT, 8, 990, 1),
        (PLAYER, COLT, 6, 0, None),
        (PLAYER, COLT, 5, 24, 2),
        (PLAYER, COLT, 1, 1000, 2),
    ])

    assert read_brawler_progress(archive_path, PLAYER, now=NOW)[COLT] == BrawlerProgress(reached_prestige=2)


def test_compares_counters_without_an_observed_reset(archive_path):
    seed(archive_path, [
        (PLAYER, COLT, 4, 800, 1),
        (PLAYER, COLT, 1, 750, None),
        (PLAYER, SHELLY, 8, 850, 0),
        (PLAYER, SHELLY, 1, 1040, 1),
        (PLAYER, SPIKE, 10, 990, 1),
        (PLAYER, SPIKE, 8, 20, None),
        (PLAYER, SPIKE, 1, 32, 2),
    ])

    assert read_brawler_progress(archive_path, PLAYER, now=NOW) == {
        COLT: BrawlerProgress(delta=-50, since=NOW - timedelta(days=4)),
        SHELLY: BrawlerProgress(delta=190),
        SPIKE: BrawlerProgress(delta=12),
    }


def test_missing_history_leaves_the_archive_unchanged(archive_path, battlelog):
    assert read_brawler_progress(archive_path, PLAYER, now=NOW) == {}
    assert not archive_path.exists()

    save_battles(archive_path, PLAYER, battlelog["items"])
    assert read_brawler_progress(archive_path, PLAYER, now=NOW) == {}
    with closing(sqlite3.connect(archive_path)) as connection:
        assert connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall() == [("battles",)]
        assert connection.execute("SELECT COUNT(*) FROM battles").fetchone() == (7,)
