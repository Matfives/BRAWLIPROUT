from datetime import datetime, timezone

import pytest

from app.prestige_goals import PrestigeGoal, calculate_goal_progress, read_prestige_goals, save_prestige_goal
from app.trophy_history import BrawlerTrophyObservation, read_brawler_trophy_observations, save_trophy_points

PLAYER = "#2ABC123"
SHELLY = 16000000


@pytest.mark.parametrize(
    ("prestige", "trophies", "target", "percent", "remaining"),
    [
        (0, 0, 1, 0, 1000),
        (0, 840, 1, 84, 160),
        (0, 999, 1, 99, 1),
        (1, 500, 3, 50, 1500),
        (1, 1500, 3, 50, 1500),
        (2, 0, 3, 66, 1000),
    ],
)
def test_progress_measures_the_full_target(prestige, trophies, target, percent, remaining):
    goal = PrestigeGoal(SHELLY, "SHELLY", target, datetime.now(timezone.utc), False)
    observation = BrawlerTrophyObservation(trophies, prestige)
    progress = calculate_goal_progress(goal, observation, current_prestige=prestige)
    assert (progress.percent, progress.trophies_remaining, progress.awaiting_confirmation) == (percent, remaining, False)


@pytest.mark.parametrize("prestige, trophies, previous", [(0, 1000, None), (1, 1000, 990), (1, 2000, None)])
def test_threshold_does_not_confirm_the_target_prestige(prestige, trophies, previous):
    goal = PrestigeGoal(SHELLY, "SHELLY", prestige + 1, datetime.now(timezone.utc), False)
    progress = calculate_goal_progress(
        goal,
        BrawlerTrophyObservation(trophies, prestige),
        current_prestige=prestige,
        previous=BrawlerTrophyObservation(previous, prestige) if previous is not None else None,
    )
    assert (progress.percent, progress.trophies_remaining, progress.awaiting_confirmation) == (100, 0, True)
    assert not goal.is_reached(prestige)


def test_a_previous_cumulative_counter_disambiguates_prestige_one_at_1000():
    goal = PrestigeGoal(SHELLY, "SHELLY", 2, datetime.now(timezone.utc), False)
    progress = calculate_goal_progress(
        goal,
        BrawlerTrophyObservation(1000, 1),
        current_prestige=1,
        previous=BrawlerTrophyObservation(1050, 1),
    )
    assert (progress.percent, progress.trophies_remaining) == (50, 1000)


@pytest.mark.parametrize("prestige, trophies", [(None, 840), (1, None), (1, 1000), (2, 1500), (0, -5)])
def test_missing_or_unproven_pairs_have_no_progress(prestige, trophies):
    goal = PrestigeGoal(SHELLY, "SHELLY", 3, datetime.now(timezone.utc), False)
    observation = BrawlerTrophyObservation(trophies, prestige)
    assert calculate_goal_progress(goal, observation, current_prestige=prestige) is None


def test_reached_goal_keeps_its_progress_without_an_observation():
    goal = PrestigeGoal(SHELLY, "SHELLY", 2, datetime.now(timezone.utc), True)
    progress = calculate_goal_progress(goal, None, current_prestige=None)
    assert (progress.percent, progress.trophies_remaining, progress.awaiting_confirmation) == (100, 0, False)


def test_reset_and_target_edit_use_the_same_archived_observation(archive_path, profile):
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    shelly = profile["brawlers"][0]
    shelly.update(prestigeLevel=0, trophies=990)
    save_trophy_points(archive_path, PLAYER, profile)
    shelly.update(prestigeLevel=1, trophies=0)
    save_trophy_points(archive_path, PLAYER, profile)

    observations = read_brawler_trophy_observations(archive_path, PLAYER, SHELLY)[SHELLY]
    assert observations.latest == BrawlerTrophyObservation(0, 1)
    assert observations.previous_known == BrawlerTrophyObservation(990, 0)

    goal, = read_prestige_goals(archive_path, PLAYER)
    progress = calculate_goal_progress(goal, observations.latest, current_prestige=1)
    assert (progress.percent, progress.trophies_remaining) == (50, 1000)

    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 4)
    updated, = read_prestige_goals(archive_path, PLAYER)
    progress = calculate_goal_progress(updated, observations.latest, current_prestige=1)
    assert (progress.percent, progress.trophies_remaining) == (25, 3000)
    assert updated.created_at == goal.created_at


def test_reading_preserves_the_latest_pair_even_if_its_prestige_is_null(archive_path, profile):
    assert read_brawler_trophy_observations(archive_path, PLAYER) == {}
    assert not archive_path.exists()
    save_trophy_points(archive_path, PLAYER, profile)
    shelly = profile["brawlers"][0]
    shelly.pop("prestigeLevel")
    shelly["trophies"] = 37
    save_trophy_points(archive_path, PLAYER, profile)
    before = archive_path.read_bytes()

    observations = read_brawler_trophy_observations(archive_path, "2abc123")[SHELLY]
    assert observations.latest == BrawlerTrophyObservation(37, None)
    assert observations.last_known == BrawlerTrophyObservation(800, 1)
    assert read_brawler_trophy_observations(archive_path, "#OTHER") == {}
    assert archive_path.read_bytes() == before
