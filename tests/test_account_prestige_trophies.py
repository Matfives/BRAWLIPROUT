import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.account_prestige_trophies import (
    read_account_prestige_trophy_history,
    save_account_prestige_trophies,
)
from app.battle_archive import save_battles
from app.trophy_history import TrophyPoint, TrophyVariation, save_trophy_points

PLAYER = "#2ABC123"
NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
REFERENCE = ((0, 900), (1, 0), (1, 300), (2, 300))


def _brawlers(*observations):
    return [
        {"id": 16000000 + index, "trophies": trophies, "prestigeLevel": prestige}
        for index, (prestige, trophies) in enumerate(observations)
    ]


def _save(path, recorded_at, *observations, tag=PLAYER):
    save_account_prestige_trophies(path, tag, {"brawlers": _brawlers(*observations)}, recorded_at=recorded_at)


def test_uses_the_cumulative_count_once_and_records_a_real_zero(archive_path):
    first = NOW - timedelta(days=8)
    _save(archive_path, first, (0, 900), (1, 0))
    _save(archive_path, NOW, (0, 900), (1, 0), (1, 1300), (2, 2300))
    history = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == (TrophyPoint(first, 0), TrophyPoint(NOW, 1600))
    assert history.variation == TrophyVariation(delta=1600)
    assert history.first_complete_at == first
    assert history.latest == history.last_observation == TrophyPoint(NOW, 1600)


@pytest.mark.parametrize("profile", [
    {}, {"brawlers": None}, {"brawlers": [{}]}, {"brawlers": [None]},
    {"brawlers": _brawlers((None, 300))}, {"brawlers": _brawlers((1, 1000))},
    {"brawlers": _brawlers((0, 800)) * 2},
])
def test_incomplete_profiles_cannot_supply_a_total(archive_path, profile):
    save_account_prestige_trophies(archive_path, PLAYER, profile, recorded_at=NOW)
    history = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == ()
    assert history.latest is None
    assert history.first_complete_at is None
    assert history.last_observation == TrophyPoint(NOW, None)


def test_an_ambiguous_pair_uses_only_earlier_distinct_readings_of_the_same_player(archive_path):
    save_trophy_points(archive_path, PLAYER, {"trophies": 5000})
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.executemany(
            """INSERT INTO brawler_trophy_points (player_tag, brawler_id, recorded_at, trophies, prestige)
            VALUES (?, 16000000, ?, ?, 1)""",
            [
                (PLAYER, (NOW - timedelta(days=2)).isoformat(), 950),
                (PLAYER, (NOW - timedelta(days=1)).isoformat(), 1000),
                (PLAYER, (NOW + timedelta(days=1)).isoformat(), 1300),
                ("#OTHER", (NOW + timedelta(days=1)).isoformat(), 950),
            ],
        )

    _save(archive_path, NOW, (1, 1000))
    _save(archive_path, NOW, (1, 1000), tag="#OTHER")
    history = read_account_prestige_trophy_history(archive_path, " 2abc123 ", now=NOW)
    assert history.latest == TrophyPoint(NOW, 1000)
    other = read_account_prestige_trophy_history(archive_path, "#OTHER", now=NOW)
    assert other.latest is None
    assert other.last_observation == TrophyPoint(NOW, None)


def test_keeps_the_date_of_each_successful_collection_even_if_the_total_is_unchanged(archive_path):
    first = NOW - timedelta(days=2)
    _save(archive_path, first, *REFERENCE)
    _save(archive_path, NOW, *REFERENCE)
    _save(archive_path, NOW, *REFERENCE)
    history = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == (TrophyPoint(first, 1600), TrophyPoint(NOW, 1600))
    assert history.variation == TrophyVariation(delta=0, since=first)


def test_period_uses_complete_reference_points_and_keeps_incomplete_dates(archive_path):
    for age, measurements in (
        (40, ((1, 200),)), (12, ((1, 240),)), (9, ((None, 500),)),
        (5, ((1, 290),)), (2, ((1, 220),)), (1, ((None, 500),)),
    ):
        _save(archive_path, NOW - timedelta(days=age), *measurements)

    recent = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert [point.trophies for point in recent.points] == [240, None, 290, 220, None]
    assert recent.latest == TrophyPoint(NOW - timedelta(days=2), 220)
    assert recent.last_observation == TrophyPoint(NOW - timedelta(days=1), None)
    assert recent.variation == TrophyVariation(delta=-20)
    assert recent.first_complete_at == NOW - timedelta(days=40)

    full = read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert full.points[0] == TrophyPoint(NOW - timedelta(days=40), 200)
    assert full.variation == TrophyVariation(delta=20, since=full.first_complete_at)


def test_starts_at_the_first_complete_profile_without_rewriting_a_legacy_archive(archive_path, battlelog):
    save_battles(archive_path, PLAYER, battlelog["items"])
    before = archive_path.read_bytes()
    empty = read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert empty.latest is None and empty.last_observation is None
    assert archive_path.read_bytes() == before

    save_trophy_points(archive_path, PLAYER, {"trophies": 42000, "brawlers": _brawlers(*REFERENCE)})

    def legacy_rows():
        with closing(sqlite3.connect(archive_path)) as connection:
            return (
                connection.execute("SELECT * FROM battles ORDER BY battle_key").fetchall(),
                connection.execute("SELECT * FROM account_trophy_points ORDER BY id").fetchall(),
                connection.execute("SELECT * FROM brawler_trophy_points ORDER BY id").fetchall(),
            )

    before = legacy_rows()
    assert read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW).points == ()
    save_account_prestige_trophies(archive_path, PLAYER, {}, recorded_at=NOW - timedelta(days=1))
    _save(archive_path, NOW, *REFERENCE)
    history = read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert history.points == (TrophyPoint(NOW, 1600),)
    assert history.first_complete_at == NOW
    assert history.variation == TrophyVariation(first_reading=True)
    assert legacy_rows() == before


def test_collector_archives_complete_and_incomplete_profiles_without_extra_requests(archive_path, client_factory, profile):
    profile["brawlers"] = _brawlers(*REFERENCE)
    client, requests = client_factory()
    assert client.get("/").status_code == 200
    first = read_account_prestige_trophy_history(archive_path, PLAYER, days=None)
    assert first.latest.trophies == 1600

    last_brawler = profile["brawlers"][-1]
    last_brawler.pop("prestigeLevel")
    assert client.get("/?refresh=1").status_code == 200
    incomplete = read_account_prestige_trophy_history(archive_path, PLAYER, days=None)
    assert incomplete.last_observation.trophies is None
    assert incomplete.latest == first.latest

    last_brawler.update(prestigeLevel=2, trophies=320)
    profile.pop("trophies")
    assert client.get("/?refresh=1").status_code == 200
    complete = read_account_prestige_trophy_history(archive_path, PLAYER, days=None)
    assert [point.trophies for point in complete.points] == [1600, None, 1620]
    assert complete.variation == TrophyVariation(delta=20, since=first.latest.recorded_at)
    assert len(requests) == 6
