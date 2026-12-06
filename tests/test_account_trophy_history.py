import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.trophy_history import (
    AccountTrophyHistory,
    TrophyPoint,
    TrophyVariation,
    read_account_trophy_history,
    save_trophy_points,
)

PLAYER = "#2ABC123"
NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def _seed(path, points):
    # Le collecteur crée la table actuelle, puis le test y place des dates déterministes.
    save_trophy_points(path, PLAYER, {"trophies": 0})
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DELETE FROM account_trophy_points")
        connection.executemany(
            "INSERT INTO account_trophy_points (player_tag, recorded_at, trophies) VALUES (?, ?, ?)",
            [(tag, date.isoformat(timespec="microseconds"), trophies) for tag, date, trophies in points],
        )


def test_full_history_keeps_only_the_actual_observations_and_the_net_change(archive_path):
    first, peak, last = (NOW - timedelta(days=age) for age in (63, 21, 1))
    _seed(archive_path, [(PLAYER, peak, 40080), (PLAYER, last, 40050), (PLAYER, first, 40000)])
    before = archive_path.read_bytes()

    history = read_account_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert history.points == (TrophyPoint(first, 40000), TrophyPoint(peak, 40080), TrophyPoint(last, 40050))
    assert history.latest == TrophyPoint(last, 40050)
    assert history.variation == TrophyVariation(delta=50, since=first)
    assert archive_path.read_bytes() == before


@pytest.mark.parametrize("days, reference_age, delta", [(7, 9, -30), (30, 30, 110), (None, 65, 1010)])
def test_period_uses_the_most_recent_reference_at_or_before_its_start(archive_path, days, reference_age, delta):
    _seed(archive_path, [
        (PLAYER, NOW - timedelta(days=age), trophies)
        for age, trophies in ((65, 39000), (41, 39700), (30, 39900), (12, 40000), (9, 40040), (1, 40010))
    ])

    history = read_account_trophy_history(archive_path, PLAYER, days=days, now=NOW)
    reference = NOW - timedelta(days=reference_age)
    assert history.points[0].recorded_at == reference
    assert history.latest == TrophyPoint(NOW - timedelta(days=1), 40010)
    assert history.variation == TrophyVariation(delta=delta, since=reference if days is None else None)


def test_short_tracking_uses_the_first_observed_date_and_a_single_point_has_its_own_state(archive_path):
    first, last = NOW - timedelta(days=4), NOW - timedelta(days=2)
    _seed(archive_path, [(PLAYER, first, 40000)])
    first_history = read_account_trophy_history(archive_path, PLAYER, now=NOW)
    assert first_history.latest == TrophyPoint(first, 40000)
    assert first_history.variation == TrophyVariation(first_reading=True)

    _seed(archive_path, [(PLAYER, first, 40000), (PLAYER, last, 40080)])
    history = read_account_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.variation == TrophyVariation(delta=80, since=first)


def test_old_history_with_no_distinct_observation_in_the_period_keeps_the_last_total(archive_path):
    first, last = NOW - timedelta(days=20), NOW - timedelta(days=12)
    _seed(archive_path, [(PLAYER, first, 40000), (PLAYER, last, 40050)])
    history = read_account_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == (TrophyPoint(last, 40050),)
    assert history.variation == TrophyVariation()


def test_history_is_scoped_to_the_normalized_player_tag(archive_path):
    first, last = NOW - timedelta(days=8), NOW - timedelta(days=1)
    _seed(archive_path, [(PLAYER, first, 40000), ("#OTHER", first, 90000), (PLAYER, last, 40020), ("#OTHER", last, 89900)])

    assert read_account_trophy_history(archive_path, " 2abc123 ", now=NOW).variation.delta == 20
    assert read_account_trophy_history(archive_path, "#OTHER", now=NOW).variation.delta == -100
    assert read_account_trophy_history(archive_path, "#UNKNOWN", now=NOW) == AccountTrophyHistory()


def test_missing_file_or_table_returns_an_empty_history_without_writing(archive_path):
    assert read_account_trophy_history(archive_path, PLAYER, now=NOW) == AccountTrophyHistory()
    assert not archive_path.exists()
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.execute("CREATE TABLE battles (player_tag TEXT)")
    before = archive_path.read_bytes()
    assert read_account_trophy_history(archive_path, PLAYER, now=NOW) == AccountTrophyHistory()
    assert archive_path.read_bytes() == before
