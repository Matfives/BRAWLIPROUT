import pytest

from app.presentation import present_brawlers
from app.trophy_history import BrawlerProgress


def test_sorts_by_trophies_descending_then_name():
    profile = {"brawlers": [
        {"name": "PIPER"},
        {"name": "SHELLY", "trophies": 800},
        {"name": "BROCK", "trophies": 0},
        {"name": "Colt", "trophies": 800},
        {"name": "MORTIS", "trophies": 1200},
        {"name": "BIBI"},
    ]}

    assert [row["name"] for row in present_brawlers(profile)] == [
        "MORTIS", "Colt", "SHELLY", "BROCK", "BIBI", "PIPER",
    ]


def test_distinguishes_zero_from_unknown_and_keeps_incomplete_brawlers(profile):
    profile["brawlers"].extend([
        {"name": "COLT", "trophies": 0, "prestigeLevel": 0, "maxWinStreak": 0},
        {"id": 16000003, "currentWinStreak": None, "maxWinStreak": False},
        None,
    ])

    assert present_brawlers(profile) == [
        {"id": 16000000, "name": "SHELLY", "trophies": 800, "prestige": 1, "current_streak": 0, "record_streak": 9, "progression": None},
        {"id": 16000005, "name": "SPIKE", "trophies": 600, "prestige": None, "current_streak": None, "record_streak": None, "progression": None},
        {"id": None, "name": "COLT", "trophies": 0, "prestige": 0, "current_streak": None, "record_streak": 0, "progression": None},
        {"id": 16000003, "name": "—", "trophies": None, "prestige": None, "current_streak": None, "record_streak": None, "progression": None},
    ]


@pytest.mark.parametrize("profile", [{}, {"brawlers": None}, {"brawlers": []}])
def test_accepts_a_missing_or_empty_roster(profile):
    assert present_brawlers(profile) == []


def test_filters_by_partial_name_ignoring_case_and_surrounding_spaces():
    profile = {"brawlers": [{"name": "Colt"}, {"name": "MICO"}, {"name": "SHELLY"}, {}]}
    assert [row["name"] for row in present_brawlers(profile, query="  cOL ")] == ["Colt"]
    assert present_brawlers(profile, query="nita") == []


@pytest.mark.parametrize("sort, field", [
    ("prestige", "prestigeLevel"),
    ("current_streak", "currentWinStreak"),
    ("record_streak", "maxWinStreak"),
])
def test_sorts_each_stat_by_value_then_name_with_unknowns_last(sort, field):
    profile = {"brawlers": [
        {"name": "SHELLY", "trophies": 800, field: 5},
        {"name": "BIBI", "trophies": 900},
        {"name": "PIPER", "trophies": 730, field: 0},
        {"name": "Colt", "trophies": 650, field: 5},
        {"name": "MORTIS", "trophies": 310, field: 6},
    ]}

    assert [row["name"] for row in present_brawlers(profile, sort=sort)] == [
        "MORTIS", "Colt", "SHELLY", "PIPER", "BIBI",
    ]


def test_progression_sort_includes_gains_zero_and_losses_before_incomparable_points():
    profile = {"brawlers": [
        {"id": 1, "name": "SHELLY", "trophies": 200},
        {"id": 2, "name": "Colt", "trophies": 300},
        {"id": 3, "name": "PIPER", "trophies": 500},
        {"id": 4, "name": "LEON", "trophies": 700},
        {"id": 5, "name": "SPIKE", "trophies": 100},
        {"id": 6, "name": "BIBI"},
        {"id": 7, "name": "NITA", "trophies": 20},
    ]}
    progress = {
        1: BrawlerProgress(delta=10),
        2: BrawlerProgress(delta=10),
        3: BrawlerProgress(delta=0),
        4: BrawlerProgress(delta=-3),
        5: BrawlerProgress(),
        7: BrawlerProgress(reached_prestige=2),
    }

    rows = present_brawlers(profile, sort="progression", progress_by_id=progress)
    assert [row["name"] for row in rows] == ["Colt", "SHELLY", "PIPER", "LEON", "BIBI", "NITA", "SPIKE"]
