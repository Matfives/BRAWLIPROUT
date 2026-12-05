import sqlite3
from contextlib import closing

import pytest

from app.battle_archive import read_ranked_battles, save_battles
from app.trophy_history import save_trophy_points

PLAYER = "#2ABC123"


def _battle(minute, **battle):
    return {
        "battleTime": f"20261205T14{minute:02d}00.000Z",
        "event": {"mode": "brawlBall", "map": "Backyard Bowl"},
        "battle": {"result": "victory", **battle},
    }


@pytest.mark.parametrize(
    ("fields", "is_ranked"),
    [
        ({"type": "soloRanked"}, True),
        ({"type": "teamRanked"}, True),
        ({"type": "ranked", "trophyChange": 8}, False),
        ({"type": "ranked"}, False),
        ({"type": "friendly"}, False),
        ({"type": "championshipChallenge"}, False),
        ({"type": "inconnu", "draft": {"picks": []}}, False),
        ({"type": []}, False),
        ({}, False),
    ],
)
def test_classifies_only_explicit_ranked_battle_types(archive_path, fields, is_ranked):
    item = _battle(1, **fields)
    save_battles(archive_path, PLAYER, [item])

    assert read_ranked_battles(archive_path, "2abc123") == ([item] if is_ranked else [])


def test_ranked_reader_filters_the_player_archive_before_taking_the_latest_twenty(archive_path):
    classified = [_battle(minute, type="soloRanked") for minute in range(22)]
    trophies = [
        _battle(minute, type="ranked", trophyChange=8)
        for minute in range(22, 46)
    ]
    save_battles(archive_path, PLAYER, trophies + classified[::-1])
    save_battles(archive_path, "#OTHER", [_battle(58, type="teamRanked")])

    # Les entrées adjacentes sur la même carte restent des lignes distinctes.
    assert read_ranked_battles(archive_path, PLAYER) == classified[-20:][::-1]


def test_ranked_reader_does_not_create_a_database_or_a_missing_table(archive_path, profile):
    assert read_ranked_battles(archive_path, PLAYER) == []
    assert not archive_path.exists()

    save_trophy_points(archive_path, PLAYER, profile)
    assert read_ranked_battles(archive_path, PLAYER) == []
    with closing(sqlite3.connect(archive_path)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'battles'").fetchone() == (0,)
