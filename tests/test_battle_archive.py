import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

from app.battle_archive import read_archive, save_battles


def test_stores_all_items_in_api_format(tmp_path, battlelog):
    path = tmp_path / "battles.sqlite3"
    items = battlelog["items"]
    items[0]["battle"]["type"] = "teamRanked"
    items[0]["battle"]["futureField"] = {"values": [None, "donnée", 0]}

    assert save_battles(path, "2abc123", items) == 7

    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute("SELECT player_tag, payload FROM battles").fetchall()
    assert {tag for tag, _ in rows} == {"#2ABC123"}
    stored_items = [json.loads(payload) for _, payload in rows]
    expected_order = sorted(items, key=lambda item: item["battleTime"], reverse=True)
    assert sorted(stored_items, key=lambda item: item["battleTime"], reverse=True) == expected_order

    total, latest = read_archive(path, "#2ABC123")
    assert total == 7
    assert latest == expected_order[:5]


def test_duplicate_time_is_scoped_to_normalized_player(tmp_path):
    path = tmp_path / "battles.sqlite3"
    first = {"battleTime": "20261205T145200.000Z", "battle": {"trophyChange": 8}}
    replay = {"battleTime": "2026-12-05T15:52:00+01:00", "battle": {}}

    assert save_battles(path, " 2abc123 ", [first]) == 1
    assert save_battles(path, "#2ABC123", [replay]) == 1
    assert save_battles(path, "#OTHER", [replay]) == 1
    assert read_archive(path, "2ABC123") == (1, [first])
    assert read_archive(path, "#OTHER") == (1, [replay])


def test_replays_incomplete_entries_without_a_usable_time(tmp_path):
    path = tmp_path / "battles.sqlite3"
    first = {"battleTime": "inconnue", "event": {"mode": "unknown", "map": "Carte A"}}
    replay = {"event": {"map": "Carte A", "mode": "unknown"}, "battleTime": "inconnue"}
    another_battle = {"battleTime": "inconnue", "event": {"map": "Carte B"}}
    without_date = {"battle": {"type": "friendly"}}

    assert save_battles(path, "#2ABC123", [first, another_battle, without_date, None]) == 3
    assert save_battles(path, "#2ABC123", [replay, without_date]) == 3
    total, latest = read_archive(path, "#2ABC123")
    assert total == 3
    assert latest == [without_date, another_battle, first]


def test_concurrent_batches_do_not_duplicate_battles(tmp_path, battlelog):
    path = tmp_path / "battles.sqlite3"
    start = Barrier(2)

    def save():
        start.wait(timeout=5)
        return save_battles(path, "#2ABC123", battlelog["items"])

    with ThreadPoolExecutor(max_workers=2) as executor:
        saves = [executor.submit(save) for _ in range(2)]
        assert [task.result(timeout=10) for task in saves] == [7, 7]

    count, _ = read_archive(path, "#2ABC123")
    assert count == 7
