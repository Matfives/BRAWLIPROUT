import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

from app.battle_archive import read_archive, read_brawler_battle_summary, read_brawler_battles, save_battles
from app.trophy_history import save_trophy_points

COLT = 16000001
SHELLY = 16000000
PLAYER = "#2ABC123"


def _match(minute, **battle):
    return {"battleTime": f"20261205T14{minute:02d}00.000Z", "battle": battle}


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


def test_filters_the_player_archive_before_taking_the_ten_most_recent(archive_path):
    matching = [
        _match(
            minute, type="ranked", trophyChange=8,
            teams=[[{"tag": " 2abc123 ", "brawler": {"id": COLT, "name": "Ancien nom"}}]],
        )
        for minute in range(12)
    ]
    other_brawler = [
        _match(
            minute, type="ranked", trophyChange=8,
            teams=[[{"tag": PLAYER, "brawler": {"id": SHELLY, "name": "COLT"}}]],
        )
        for minute in range(12, 24)
    ]
    shared = _match(24, type="ranked", trophyChange=8, players=[
        {"tag": PLAYER, "brawler": {"id": COLT}}, {"tag": "#OTHER", "brawler": {"id": COLT}},
    ])
    save_battles(archive_path, PLAYER, other_brawler + matching)
    save_battles(archive_path, "#OTHER", [shared])

    _, homepage = read_archive(archive_path, PLAYER)
    assert homepage == other_brawler[-5:][::-1]
    assert read_brawler_battles(archive_path, "2abc123", COLT, "Colt") == matching[-10:][::-1]
    assert read_brawler_battle_summary(archive_path, "2abc123", COLT) == (12, matching[-10:][::-1])
    assert read_brawler_battle_summary(archive_path, "other", COLT) == (1, [shared])


def test_ignores_the_colt_played_by_an_adversary_or_a_teammate(archive_path):
    own_pick = {"tag": PLAYER, "brawler": {"id": SHELLY, "name": "SHELLY"}}
    another_pick = {"tag": "#OTHER", "brawler": {"id": COLT, "name": "COLT"}}
    adversary = _match(1, type="ranked", trophyChange=8, teams=[[another_pick], [own_pick]], starPlayer=another_pick)
    teammate = _match(2, type="ranked", trophyChange=8, teams=[[another_pick, own_pick]])
    no_own_pick = _match(3, type="ranked", trophyChange=8, players=[another_pick], starPlayer=another_pick)
    save_battles(archive_path, PLAYER, [adversary, teammate, no_own_pick])

    assert read_brawler_battles(archive_path, PLAYER, COLT, "COLT") == []
    assert read_brawler_battle_summary(archive_path, PLAYER, COLT) == (0, [])


def test_reads_solo_and_duels_with_colt_in_the_players_lineup(archive_path):
    solo = _match(1, type="ranked", mode="soloShowdown", trophyChange=4, rank=3, players=[
        {"tag": "#OTHER", "brawler": {"id": SHELLY}},
        {"tag": PLAYER, "brawler": {"name": "colt"}},
    ])
    duel = _match(2, type="ranked", mode="duels", trophyChange=9, players=[
        {"tag": "#OTHER", "brawlers": [{"id": SHELLY}, {"id": 16000012}]},
        {"tag": "2abc123", "brawlers": [{"id": SHELLY}, {"id": COLT}, {"id": 16000005}, {"id": COLT}]},
    ])
    save_battles(archive_path, PLAYER, [duel, solo])

    assert read_brawler_battles(archive_path, PLAYER, COLT, "COLT") == [duel, solo]
    assert read_brawler_battles(archive_path, PLAYER, 16000005) == [duel]
    assert read_brawler_battle_summary(archive_path, PLAYER, COLT) == (2, [duel, solo])
    assert read_brawler_battle_summary(archive_path, PLAYER, 16000005) == (1, [duel])
    assert read_brawler_battle_summary(archive_path, PLAYER, SHELLY) == (1, [duel])
    assert read_brawler_battle_summary(archive_path, PLAYER, 16000012) == (0, [])


def test_reading_missing_battle_archive_leaves_the_database_untouched(archive_path, profile):
    assert read_brawler_battles(archive_path, PLAYER, COLT) == []
    assert read_brawler_battle_summary(archive_path, PLAYER, COLT) == (0, [])
    assert not archive_path.exists()
    save_trophy_points(archive_path, PLAYER, profile)

    assert read_brawler_battles(archive_path, PLAYER, COLT) == []
    assert read_brawler_battle_summary(archive_path, PLAYER, COLT) == (0, [])
    with closing(sqlite3.connect(archive_path)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'battles'").fetchone() == (0,)
