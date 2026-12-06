import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.prestige_goals import calculate_goal_history
from app.trophy_history import (
    SCHEMA,
    BrawlerTrophyObservation,
    DatedBrawlerTrophyObservation,
    read_brawler_trophy_timelines,
)

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
PLAYER = "#2ABC123"
SHELLY, COLT, SPIKE = 16000000, 16000001, 16000005


def _timeline(*points):
    return tuple(
        DatedBrawlerTrophyObservation(NOW - timedelta(days=age), BrawlerTrophyObservation(trophies, prestige))
        for age, trophies, prestige in points
    )


@pytest.mark.parametrize("before, after, expected", [((990, 0), (10, 1), 20), ((250, 1), (220, 1), -30)])
def test_short_history_measures_the_net_change_including_across_a_reset(before, after, expected):
    timeline = _timeline((5, *before), (1, *after))
    history = calculate_goal_history(timeline, now=NOW)
    assert history.variation.delta == expected
    assert history.variation.since == timeline[0].recorded_at
    assert history.points[-1].trophies - history.points[0].trophies == expected


@pytest.mark.parametrize("days, baseline, delta", [(7, 7, 30), (30, 31, 110), (None, 60, 150)])
def test_period_uses_the_most_recent_reference_at_or_before_its_cutoff(days, baseline, delta):
    timeline = _timeline((60, 640, 0), (31, 680, 0), (12, 720, 0), (7, 760, 0), (6, 780, 0), (1, 790, 0))
    history = calculate_goal_history(timeline, days=days, now=NOW)
    assert history.points[0].recorded_at == NOW - timedelta(days=baseline)
    assert history.variation.delta == delta
    assert history.variation.since == (timeline[0].recorded_at if days is None else None)


def test_uninterpretable_observations_stay_gaps_even_with_later_evidence():
    history = calculate_goal_history(_timeline((8, 990, 0), (5, 1000, 1), (3, 10, 1), (1, 30, None)), now=NOW)
    assert [point.trophies for point in history.points] == [990, None, 1010, None]
    assert history.variation.delta is None


def test_a_reading_before_the_period_can_interpret_the_baseline_but_not_fill_a_later_gap():
    history = calculate_goal_history(
        _timeline((9, 980, 1), (7, 1000, 1), (5, 44, None), (3, 10, 2), (1, 20, 2)), now=NOW
    )
    assert [point.trophies for point in history.points] == [2000, None, 2010, 2020]
    assert history.variation.delta == 20
    assert history.variation.since is None


def test_an_uninterpretable_reference_does_not_get_replaced_by_a_different_date():
    history = calculate_goal_history(_timeline((9, 960, 0), (7, 12, None), (1, 20, 1)), now=NOW)
    assert [point.trophies for point in history.points] == [None, 1020]
    assert history.variation.delta is None


def test_first_reading_zero_change_and_missing_measurement_have_separate_states():
    first = calculate_goal_history(_timeline((1, 0, 0)), now=NOW).variation
    assert first.first_reading and first.delta is None
    zero = calculate_goal_history(_timeline((2, 840, 0), (1, 840, 0)), now=NOW).variation
    assert not zero.first_reading and zero.delta == 0
    stale = calculate_goal_history(_timeline((30, 800, 0), (20, 840, 0)), now=NOW).variation
    assert not stale.first_reading and stale.delta is None
    invalid = calculate_goal_history(_timeline((1, 840, None)), now=NOW).variation
    assert not invalid.first_reading and invalid.delta is None
    assert not calculate_goal_history((), now=NOW).points


def test_timelines_read_selected_brawlers_for_one_player_with_one_query(archive_path, monkeypatch):
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        for statement in SCHEMA:
            connection.execute(statement)
        for tag, brawler_id, age, trophies, prestige in (
            (PLAYER, SHELLY, 1, 10, 1), (PLAYER, SHELLY, 8, 990, 0),
            (PLAYER, COLT, 2, 650, 0), (PLAYER, SPIKE, 1, 330, 0),
            ("#OTHER", SHELLY, 0, 700, 2),
        ):
            connection.execute(
                "INSERT INTO brawler_trophy_points (player_tag, brawler_id, recorded_at, trophies, prestige) "
                "VALUES (?, ?, ?, ?, ?)",
                (tag, brawler_id, (NOW - timedelta(days=age)).isoformat(), trophies, prestige),
            )

    queries = []
    open_sqlite = sqlite3.connect

    def trace_query(*args, **kwargs):
        assert "mode=ro" in args[0]
        connection = open_sqlite(*args, **kwargs)
        connection.set_trace_callback(queries.append)
        return connection

    monkeypatch.setattr(sqlite3, "connect", trace_query)
    histories = read_brawler_trophy_timelines(archive_path, "2abc123", (SHELLY, COLT))
    assert len(queries) == 1
    assert set(histories) == {SHELLY, COLT}
    assert histories[SHELLY].timeline == _timeline((8, 990, 0), (1, 10, 1))
    assert histories[COLT].latest == BrawlerTrophyObservation(650, 0)
