"""Relevés du profil Classé, indépendants du résultat des batailles."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import normalize_tag
from app.trophy_history import TrophyPoint


@dataclass(frozen=True)
class RankedHistory:
    rank: str = ""
    elo: int | None = None
    observed_at: datetime | None = None
    points: tuple[TrophyPoint, ...] = ()


def ranked_path(archive: Path) -> Path:
    """Le schéma de reprise de la base principale refuse les tables supplémentaires."""
    return archive.with_name(archive.name + ".ranked.sqlite3")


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
    with closing(sqlite3.connect(ranked_path(path))) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS ranked_profile_points (
                player_tag TEXT NOT NULL, recorded_at TEXT NOT NULL,
                last_seen TEXT NOT NULL, rank_name TEXT NOT NULL, elo INTEGER, season INTEGER,
                PRIMARY KEY (player_tag, recorded_at)
            ) WITHOUT ROWID
        """)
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


def read_ranked_history(path: Path, tag: str, cutoff: datetime | None) -> RankedHistory:
    try:
        return _read_points(ranked_path(path), tag, cutoff)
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
            SELECT recorded_at, last_seen, rank_name, elo FROM ranked_profile_points
            WHERE player_tag = ? ORDER BY recorded_at
        """, (normalize_tag(tag),)).fetchall()
    if not rows:
        return RankedHistory()
    _, last, rank, elo = rows[-1]
    # Adaptateur pour le composant SVG commun. Les valeurs sont exclusivement des ELO.
    points = []
    for first, seen, _, value in rows:
        start, end = datetime.fromisoformat(first), datetime.fromisoformat(seen)
        if cutoff and end < cutoff:
            continue
        points.append(TrophyPoint(end if cutoff and start < cutoff else start, value))
    return RankedHistory(rank, elo, datetime.fromisoformat(last), tuple(points))
