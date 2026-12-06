import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from threading import Barrier

import pytest

from app.battle_archive import save_battles
from app.prestige_goals import mark_reached_goals, read_prestige_goals, remove_prestige_goal, save_prestige_goal
from app.trophy_history import read_brawler_prestiges, save_trophy_points

PLAYER = "#2ABC123"
OTHER_PLAYER = "#OTHER"
SHELLY = 16000000
SPIKE = 16000005


def test_target_round_trips_and_modification_keeps_its_creation_date(archive_path):
    save_prestige_goal(archive_path, " 2abc123 ", SHELLY, "SHELLY", 2)
    original, = read_prestige_goals(archive_path, PLAYER)
    assert (original.brawler_id, original.brawler_name, original.target_prestige) == (SHELLY, "SHELLY", 2)
    assert original.created_at.utcoffset() == timedelta(0)

    save_prestige_goal(archive_path, PLAYER, SHELLY, "Shelly", 4)
    modified, = read_prestige_goals(archive_path, PLAYER)
    assert (modified.brawler_name, modified.target_prestige, modified.created_at) == ("Shelly", 4, original.created_at)


def test_same_brawler_can_have_different_goals_for_different_players(archive_path):
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    save_prestige_goal(archive_path, PLAYER, SPIKE, "SPIKE", 1)
    save_prestige_goal(archive_path, OTHER_PLAYER, SHELLY, "SHELLY", 3)

    assert [(goal.brawler_id, goal.target_prestige) for goal in read_prestige_goals(archive_path, PLAYER)] == [
        (SHELLY, 2), (SPIKE, 1),
    ]
    assert read_prestige_goals(archive_path, OTHER_PLAYER, brawler_id=SPIKE) == []
    remove_prestige_goal(archive_path, PLAYER, SHELLY)
    assert [goal.brawler_id for goal in read_prestige_goals(archive_path, PLAYER)] == [SPIKE]
    assert [goal.target_prestige for goal in read_prestige_goals(archive_path, OTHER_PLAYER)] == [3]


def test_double_submission_stores_a_single_goal(archive_path):
    start = Barrier(2)

    def save():
        start.wait(timeout=5)
        save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        submissions = [executor.submit(save) for _ in range(2)]
        for submission in submissions:
            submission.result(timeout=10)

    goal, = read_prestige_goals(archive_path, PLAYER)
    assert goal.target_prestige == 2


@pytest.mark.parametrize("target", [0, -2, True, 2.0, "2", 2**63])
def test_invalid_target_does_not_create_a_goal(archive_path, target):
    with pytest.raises(ValueError, match="entier positif"):
        save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", target)
    assert not archive_path.exists()


def test_last_known_prestige_and_reached_status_are_local_and_scoped(archive_path, profile):
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    save_prestige_goal(archive_path, PLAYER, SPIKE, "SPIKE", 1)
    shelly_goal, spike_goal = read_prestige_goals(archive_path, PLAYER)
    assert read_brawler_prestiges(archive_path, PLAYER) == {}
    assert not shelly_goal.is_reached(None)
    assert not spike_goal.is_reached(0)

    save_trophy_points(archive_path, PLAYER, profile)
    assert read_brawler_prestiges(archive_path, PLAYER) == {SHELLY: 1}
    assert not shelly_goal.is_reached(1)

    shelly, spike = profile["brawlers"]
    shelly.update(prestigeLevel=2, trophies=15)
    spike["prestigeLevel"] = 0
    save_trophy_points(archive_path, PLAYER, profile)
    shelly.pop("prestigeLevel")
    shelly["trophies"] = 25
    save_trophy_points(archive_path, PLAYER, profile)
    shelly["prestigeLevel"] = 4
    save_trophy_points(archive_path, OTHER_PLAYER, profile)

    assert read_brawler_prestiges(archive_path, PLAYER) == {SHELLY: 2, SPIKE: 0}
    assert read_brawler_prestiges(archive_path, PLAYER, SHELLY) == {SHELLY: 2}
    assert read_brawler_prestiges(archive_path, OTHER_PLAYER, SHELLY) == {SHELLY: 4}
    assert shelly_goal.is_reached(2)
    assert shelly_goal in read_prestige_goals(archive_path, PLAYER)


def test_goals_never_change_existing_trophy_points_or_battles(archive_path, profile, battlelog):
    assert read_prestige_goals(archive_path, PLAYER) == []
    remove_prestige_goal(archive_path, PLAYER, SHELLY)
    assert not archive_path.exists()
    save_battles(archive_path, PLAYER, battlelog["items"])
    save_trophy_points(archive_path, PLAYER, profile)
    profile["brawlers"][0]["trophies"] += 12
    save_trophy_points(archive_path, PLAYER, profile)

    def history_snapshot():
        with closing(sqlite3.connect(archive_path)) as connection:
            return (
                connection.execute("SELECT * FROM battles ORDER BY rowid").fetchall(),
                connection.execute("SELECT * FROM account_trophy_points ORDER BY id").fetchall(),
                connection.execute("SELECT * FROM brawler_trophy_points ORDER BY id").fetchall(),
            )

    before = history_snapshot()
    assert read_prestige_goals(archive_path, PLAYER) == []
    remove_prestige_goal(archive_path, PLAYER, SHELLY)
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 5)
    remove_prestige_goal(archive_path, "2abc123", SHELLY)
    remove_prestige_goal(archive_path, PLAYER, SHELLY)

    assert read_prestige_goals(archive_path, PLAYER) == []
    assert history_snapshot() == before


def test_reached_status_survives_later_observations_and_only_resets_on_a_new_target(archive_path, profile):
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    save_prestige_goal(archive_path, PLAYER, SPIKE, "SPIKE", 1)
    save_prestige_goal(archive_path, OTHER_PLAYER, SHELLY, "SHELLY", 2)
    shelly, spike = profile["brawlers"]
    shelly["prestigeLevel"] = 2
    spike["prestigeLevel"] = 0
    mark_reached_goals(archive_path, "2abc123", profile)

    shelly["prestigeLevel"] = 1
    mark_reached_goals(archive_path, PLAYER, profile)
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    shelly_goal, spike_goal = read_prestige_goals(archive_path, PLAYER)
    assert shelly_goal.is_reached(1)
    assert shelly_goal.is_reached(None)
    assert not spike_goal.is_reached(0)
    assert not read_prestige_goals(archive_path, OTHER_PLAYER)[0].is_reached(None)

    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 3)
    modified, = read_prestige_goals(archive_path, PLAYER, brawler_id=SHELLY)
    assert modified.created_at == shelly_goal.created_at
    assert not modified.is_reached(None)
