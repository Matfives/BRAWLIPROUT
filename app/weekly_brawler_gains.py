"""Classement local des gains de trophées des sept derniers jours."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.battle_archive import read_trophy_results_by_brawler
from app.battle_stats import BattleResults
from app.brawler_catalog import brawler_display_name, brawler_name_key
from app.prestige_goals import calculate_goal_history
from app.trophy_history import TrophyVariation, read_brawler_trophy_timelines

WEEK_DAYS = 7
TOP_LIMIT = 5


@dataclass(frozen=True)
class WeeklyBrawlerGain:
    brawler_id: int
    name: str
    variation: TrophyVariation
    results: BattleResults


@dataclass(frozen=True)
class WeeklyBrawlerGains:
    rows: tuple[WeeklyBrawlerGain, ...] = ()
    has_comparison: bool = False


def read_weekly_brawler_gains(
    path: Path, player_tag: str, *, now: datetime | None = None, results_reader=None,
) -> WeeklyBrawlerGains:
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    candidates = []
    has_comparison = False
    observations_by_id = read_brawler_trophy_timelines(path, player_tag)
    for brawler_id, observations in observations_by_id.items():
        timeline = tuple(point for point in observations.timeline if point.recorded_at <= now_utc)
        variation = calculate_goal_history(timeline, days=WEEK_DAYS, now=now_utc).variation
        if variation.delta is None:
            continue
        has_comparison = True
        if variation.delta > 0:
            name = brawler_display_name(brawler_id, observations.brawler_name or f"Brawler #{brawler_id}")
            candidates.append((brawler_id, name, variation))

    if not candidates and results_reader is None:
        return WeeklyBrawlerGains(has_comparison=has_comparison)

    candidates.sort(key=lambda entry: (-entry[2].delta, brawler_name_key(entry[1]), entry[0]))
    top = candidates[:TOP_LIMIT]
    # Le tableau de bord agrège les modes et les résultats des meilleurs brawlers en une seule passe.
    results = (results_reader or read_trophy_results_by_brawler)(
        path, player_tag, {brawler_id: observations_by_id[brawler_id].brawler_name or "" for brawler_id, _, _ in top},
        window=(now_utc - timedelta(days=WEEK_DAYS), now_utc),
    )
    rows = tuple(
        WeeklyBrawlerGain(brawler_id, name, variation, results[brawler_id])
        for brawler_id, name, variation in top
    )
    return WeeklyBrawlerGains(rows=rows, has_comparison=has_comparison)
