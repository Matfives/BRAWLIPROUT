import pytest

from app.presentation import present_brawlers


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
        {"name": "SHELLY", "trophies": 800, "prestige": 1, "current_streak": 0, "record_streak": 9},
        {"name": "SPIKE", "trophies": 600, "prestige": None, "current_streak": None, "record_streak": None},
        {"name": "COLT", "trophies": 0, "prestige": 0, "current_streak": None, "record_streak": 0},
        {"name": "—", "trophies": None, "prestige": None, "current_streak": None, "record_streak": None},
    ]


@pytest.mark.parametrize("profile", [{}, {"brawlers": None}, {"brawlers": []}])
def test_accepts_a_missing_or_empty_roster(profile):
    assert present_brawlers(profile) == []
