import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from threading import Barrier

from app.battle_archive import read_archive, save_battles
from app.trophy_history import save_trophy_points


def rows(path, statement):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(statement).fetchall()


def test_starts_each_series_in_utc_and_ignores_identical_readings(archive_path, profile):
    first = save_trophy_points(archive_path, " 2abc123 ", profile)
    assert first.delta == 0
    assert first.only_baseline
    assert first.started_at.utcoffset() == timedelta(0)
    assert save_trophy_points(archive_path, "#2ABC123", profile) == first

    account = rows(archive_path, "SELECT player_tag, trophies, recorded_at FROM account_trophy_points")
    brawlers = rows(archive_path, """
        SELECT player_tag, brawler_id, brawler_name, trophies, prestige, recorded_at
        FROM brawler_trophy_points ORDER BY id
        """)
    assert len(account) == 1
    tag, trophies, stamp = account[0]
    assert (tag, trophies) == ("#2ABC123", 42137)
    assert datetime.fromisoformat(stamp) == first.started_at
    assert brawlers == [
        ("#2ABC123", 16000000, "SHELLY", 800, 1, stamp),
        ("#2ABC123", 16000005, "SPIKE", 600, None, stamp),
    ]


def test_keeps_rises_and_falls_including_a_return_to_the_first_value(archive_path, profile):
    save_trophy_points(archive_path, "#2ABC123", profile)
    profile["trophies"] += 10
    profile["brawlers"][0]["trophies"] = 810
    higher = save_trophy_points(archive_path, "#2ABC123", profile)
    assert higher.delta == 10
    assert not higher.only_baseline

    profile["trophies"] -= 10
    profile["brawlers"][0]["trophies"] = 800
    lower = save_trophy_points(archive_path, "#2ABC123", profile)
    assert lower.delta == 0
    assert not lower.only_baseline

    assert rows(archive_path, "SELECT trophies FROM account_trophy_points ORDER BY id") == [
        (42137,), (42147,), (42137,),
    ]
    assert rows(archive_path, """
        SELECT trophies FROM brawler_trophy_points WHERE brawler_id = 16000000 ORDER BY id
        """) == [(800,), (810,), (800,)]


def test_tracks_opposite_brawler_changes_without_an_account_change(archive_path, profile):
    save_trophy_points(archive_path, "#2ABC123", profile)
    shelly, spike = profile["brawlers"]
    shelly["trophies"] += 10
    shelly["name"] = "SHELLY RENOMMÉE"
    spike["trophies"] -= 10
    profile["brawlers"].reverse()

    progress = save_trophy_points(archive_path, "#2ABC123", profile)
    assert progress.only_baseline
    assert progress.delta == 0
    assert rows(archive_path, "SELECT trophies FROM account_trophy_points") == [(42137,)]
    assert rows(archive_path, """
        SELECT brawler_id, brawler_name, trophies FROM brawler_trophy_points ORDER BY brawler_id, id
        """) == [
            (16000000, "SHELLY", 800), (16000000, "SHELLY RENOMMÉE", 810),
            (16000005, "SPIKE", 600), (16000005, "SPIKE", 590),
        ]


def test_missing_prestige_preserves_last_confirmed_value(archive_path, profile):
    save_trophy_points(archive_path, "#2ABC123", profile)
    shelly, spike = profile["brawlers"]
    del shelly["prestigeLevel"]
    save_trophy_points(archive_path, "#2ABC123", profile)
    shelly["trophies"] = 810
    save_trophy_points(archive_path, "#2ABC123", profile)
    shelly["prestigeLevel"] = 1
    save_trophy_points(archive_path, "#2ABC123", profile)
    shelly["prestigeLevel"] = 2
    spike["prestigeLevel"] = 0
    save_trophy_points(archive_path, "#2ABC123", profile)

    assert rows(archive_path, "SELECT trophies FROM account_trophy_points") == [(42137,)]
    assert rows(archive_path, """
        SELECT brawler_id, trophies, prestige FROM brawler_trophy_points ORDER BY brawler_id, id
        """) == [
            (16000000, 800, 1), (16000000, 810, None), (16000000, 810, 2),
            (16000005, 600, None), (16000005, 600, 0),
        ]


def test_each_player_has_a_separate_baseline(archive_path, profile):
    save_trophy_points(archive_path, "#2ABC123", profile)
    profile["tag"] = "#OTHER"
    second = save_trophy_points(archive_path, "#OTHER", profile)
    assert second.only_baseline
    assert second.delta == 0
    assert rows(archive_path, "SELECT player_tag, trophies FROM account_trophy_points ORDER BY id") == [
        ("#2ABC123", 42137), ("#OTHER", 42137),
    ]
    assert rows(archive_path, "SELECT player_tag, COUNT(*) FROM brawler_trophy_points GROUP BY player_tag") == [
        ("#2ABC123", 2), ("#OTHER", 2),
    ]


def test_invalid_total_does_not_create_a_baseline(archive_path, profile):
    profile["trophies"] = None
    assert save_trophy_points(archive_path, "#2ABC123", profile) is None
    assert not archive_path.exists()


def test_concurrent_refreshes_insert_each_change_once(archive_path, profile):
    start = Barrier(2)

    def save():
        start.wait(timeout=5)
        return save_trophy_points(archive_path, "#2ABC123", profile)

    with ThreadPoolExecutor(max_workers=2) as executor:
        saves = [executor.submit(save) for _ in range(2)]
        assert [task.result(timeout=10).delta for task in saves] == [0, 0]
        profile["trophies"] += 1
        profile["brawlers"][0]["trophies"] += 1
        saves = [executor.submit(save) for _ in range(2)]
        assert [task.result(timeout=10).delta for task in saves] == [1, 1]

    assert rows(archive_path, "SELECT trophies FROM account_trophy_points ORDER BY id") == [(42137,), (42138,)]
    assert rows(archive_path, "SELECT brawler_id, trophies FROM brawler_trophy_points ORDER BY id") == [
        (16000000, 800), (16000005, 600), (16000000, 801),
    ]


def test_adding_trophy_tables_keeps_the_v1_archive(archive_path, profile, battlelog):
    # Le stockage V1 crée seulement la table battles dans ce fichier temporaire.
    assert save_battles(archive_path, "#2ABC123", battlelog["items"]) == 7
    before = rows(archive_path, "SELECT * FROM battles ORDER BY rowid")
    assert rows(archive_path, "SELECT name FROM sqlite_master WHERE type = 'table'") == [("battles",)]

    assert save_trophy_points(archive_path, "#2ABC123", profile).only_baseline

    assert rows(archive_path, "SELECT * FROM battles ORDER BY rowid") == before
    assert read_archive(archive_path, "#2ABC123")[0] == 7
