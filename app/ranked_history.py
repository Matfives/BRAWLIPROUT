"""Relevés du profil Classé, indépendants du résultat des batailles."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import normalize_tag
from app.trophy_history import TrophyPoint, select_account_trophy_period


@dataclass(frozen=True)
class RankedHistory:
    rank: str = ""
    elo: int | None = None
    observed_at: datetime | None = None
    points: tuple[TrophyPoint, ...] = ()
    season_breaks: frozenset[datetime] = frozenset()
    delta: int | None = None


RANKED_SCHEMA = """
CREATE TABLE IF NOT EXISTS ranked_profile_points (
    player_tag TEXT NOT NULL, recorded_at TEXT NOT NULL,
    last_seen TEXT NOT NULL, rank_name TEXT NOT NULL, elo INTEGER, season INTEGER,
    PRIMARY KEY (player_tag, recorded_at)
) WITHOUT ROWID
"""


def _number(value: object) -> int | None:
    return value if type(value) is int and 0 <= value < 2**63 else None


def save_ranked_profile(path: Path, tag: str, profile: dict, recorded_at: datetime) -> None:
    name = profile.get("rankedRankName")
    rank = name.strip() if isinstance(name, str) else ""
    level = _number(profile.get("rankedRank"))
    if not rank and level is not None:
        rank = f"Rang {level}"
    elo = _number(profile.get("rankedElo"))
    if not rank and elo is None:
        return
    season = _number(profile.get("rankedSeasonId"))
    stamp = recorded_at.astimezone(timezone.utc).isoformat(timespec="microseconds")
    tag = normalize_tag(tag)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(RANKED_SCHEMA)
        latest = db.execute("""
            SELECT recorded_at, last_seen, rank_name, elo, season FROM ranked_profile_points
            WHERE player_tag = ? ORDER BY recorded_at DESC LIMIT 1
        """, (tag,)).fetchone()
        if latest and stamp <= latest[1]:
            return
        if latest and latest[2:] == (rank, elo, season) and latest[0][:10] == stamp[:10]:
            db.execute("""
                UPDATE ranked_profile_points SET last_seen = ?
                WHERE player_tag = ? AND recorded_at = ?
            """, (stamp, tag, latest[0]))
        else:
            db.execute("""
                INSERT INTO ranked_profile_points (player_tag, recorded_at, last_seen, rank_name, elo, season)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (tag, stamp, stamp, rank, elo, season))


def read_ranked_history(path: Path, tag: str, cutoff: datetime | None, *, day=None) -> RankedHistory:
    try:
        if day and path.is_file():
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
                tag = normalize_tag(tag)
                if not db.execute("SELECT 1 FROM sqlite_master WHERE name='ranked_profile_points'").fetchone():
                    return RankedHistory()
                return day_rankings(db, [tag], day).get(tag, RankedHistory())
        return _read_points(path, tag, cutoff)
    except sqlite3.Error:
        logging.getLogger(__name__).warning("Lecture des relevés Classé indisponible.")
        return RankedHistory()


def _read_points(path: Path, tag: str, cutoff: datetime | None) -> RankedHistory:
    if not path.is_file():
        return RankedHistory()
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='ranked_profile_points'").fetchone():
            return RankedHistory()
        rows = db.execute("""
            SELECT recorded_at, last_seen, rank_name, elo, season FROM ranked_profile_points
            WHERE player_tag = ? ORDER BY recorded_at
        """, (normalize_tag(tag),)).fetchall()
    if not rows:
        return RankedHistory()
    _, last, rank, elo, _ = rows[-1]
    # Adaptateur pour le composant SVG commun. Les valeurs sont exclusivement des ELO.
    points = []
    previous_season = None
    breaks = set()
    for first, seen, _, value, season in rows:
        start, end = datetime.fromisoformat(first), datetime.fromisoformat(seen)
        if cutoff and end < cutoff:
            continue
        stamp = end if cutoff and start < cutoff else start
        # Une chute d’ELO seule ne prouve pas un changement de saison.
        if season is not None and previous_season is not None and season != previous_season:
            breaks.add(stamp)
        previous_season = season
        points.append(TrophyPoint(stamp, value))
    return RankedHistory(rank, elo, datetime.fromisoformat(last), tuple(points), frozenset(breaks))


def day_rankings(db, tags, day):
    """Deux bornes réelles par relevé compacté, jamais de point extrapolé à minuit."""
    if not tags:
        return {}
    marks = ",".join("?" for _ in tags)
    params = (*tags, *(t.isoformat(timespec="microseconds") for t in day.window))
    rows = db.execute(f"""
        SELECT player_tag, recorded_at, last_seen, rank_name, elo, season
        FROM ranked_profile_points
        WHERE player_tag IN ({marks}) AND last_seen >= ? AND recorded_at <= ?
        ORDER BY player_tag, recorded_at
    """, params)
    samples = {}
    for tag, first, last, name, elo, season in rows:
        for stamp in sorted({first, last}):
            at = datetime.fromisoformat(stamp)
            if day.start <= at <= day.end:
                samples.setdefault(tag, []).append((TrophyPoint(at, elo), name, season))

    histories = {}
    for tag, entries in samples.items():
        points = tuple(point for point, _, _ in entries)
        seasons = [season for _, _, season in entries]
        breaks = frozenset(points[i].recorded_at for i in range(1, len(points))
                           if seasons[i] != seasons[i-1] or seasons[i] is None)
        comparable = not breaks and seasons[0] is not None and all(p.trophies is not None for p in points)
        delta = select_account_trophy_period(points, days=None).variation.delta if comparable else None
        last, name, _ = entries[-1]
        histories[tag] = RankedHistory(name, last.trophies, last.recorded_at, points, breaks, delta)
    return histories
