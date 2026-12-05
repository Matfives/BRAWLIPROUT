"""Relevés locaux des trophées du compte et de ses brawlers."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path

from app.config import normalize_tag

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS account_trophy_points (
        id INTEGER PRIMARY KEY,
        player_tag TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        trophies INTEGER NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS account_trophy_points_player
    ON account_trophy_points (player_tag, id)
    """,
    """
    CREATE TABLE IF NOT EXISTS brawler_trophy_points (
        id INTEGER PRIMARY KEY,
        player_tag TEXT NOT NULL,
        brawler_id INTEGER NOT NULL,
        brawler_name TEXT,
        recorded_at TEXT NOT NULL,
        trophies INTEGER NOT NULL,
        prestige INTEGER
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS brawler_trophy_points_player_and_brawler
    ON brawler_trophy_points (player_tag, brawler_id, id)
    """,
)


@dataclass(frozen=True)
class TrophyProgress:
    delta: int
    started_at: datetime
    only_baseline: bool


@dataclass(frozen=True)
class BrawlerProgress:
    """Écart mesuré, passage de prestige ou début de suivi avec un seul point."""

    delta: int | None = None
    since: datetime | None = None
    reached_prestige: int | None = None


def _brawler_progress(points: list[sqlite3.Row], cutoff: str) -> BrawlerProgress:
    if len(points) == 1:
        return BrawlerProgress()

    baseline_index = next(
        (i for i in range(len(points) - 1, -1, -1) if points[i]["recorded_at"] <= cutoff),
        None,
    )
    since = None
    if baseline_index is None:
        baseline_index = 0
        since = datetime.fromisoformat(points[0]["recorded_at"])

    baseline = points[baseline_index]
    previous_prestige = next(
        (point["prestige"] for point in reversed(points[:baseline_index + 1]) if point["prestige"] is not None),
        None,
    )
    previous_trophies = baseline["trophies"]
    reached_prestige = None
    for point in points[baseline_index + 1:]:
        prestige = point["prestige"]
        if prestige is None:
            continue
        # On ne déduit une remise à zéro que de deux niveaux confirmés et d'une baisse du compteur.
        if previous_prestige is not None and prestige > previous_prestige and point["trophies"] < previous_trophies:
            reached_prestige = prestige
        previous_prestige = prestige
        previous_trophies = point["trophies"]

    if reached_prestige is not None:
        return BrawlerProgress(since=since, reached_prestige=reached_prestige)
    return BrawlerProgress(delta=points[-1]["trophies"] - baseline["trophies"], since=since)


def read_brawler_progress(
    path: Path, player_tag: str, *, now: datetime | None = None
) -> dict[int, BrawlerProgress]:
    """Lit en une requête les relevés du joueur et calcule les écarts par ID."""
    if not path.is_file():
        return {}
    player_tag = normalize_tag(player_tag)
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = (now_utc - timedelta(days=7)).isoformat(timespec="microseconds")
    uri = path.resolve().as_uri() + "?mode=ro"

    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute(
                """
                SELECT brawler_id, recorded_at, trophies, prestige
                FROM brawler_trophy_points
                WHERE player_tag = ?
                ORDER BY brawler_id, recorded_at, id
                """,
                (player_tag,),
            )
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: brawler_trophy_points":
                return {}  # Une ancienne archive peut ne contenir que les parties.
            raise

        return {
            brawler_id: _brawler_progress(list(points), cutoff)
            for brawler_id, points in groupby(rows, key=lambda row: row["brawler_id"])
        }


def _nonnegative_int(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _save_brawler_points(
    connection: sqlite3.Connection, player_tag: str, recorded_at: str, entries: object
) -> None:
    if not isinstance(entries, list):
        return

    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        brawler_id = _nonnegative_int(entry.get("id"))
        trophies = _nonnegative_int(entry.get("trophies"))
        if not brawler_id or trophies is None or brawler_id in seen:
            continue
        seen.add(brawler_id)
        name = entry.get("name")
        name = name if isinstance(name, str) and name else None
        prestige = _nonnegative_int(entry.get("prestigeLevel"))

        previous = connection.execute(
            """
            SELECT trophies FROM brawler_trophy_points
            WHERE player_tag = ? AND brawler_id = ? ORDER BY id DESC LIMIT 1
            """,
            (player_tag, brawler_id),
        ).fetchone()
        if previous is not None and trophies == previous["trophies"]:
            if prestige is None:
                continue
            # Un point aux trophées modifiés peut avoir un prestige inconnu.
            last_known = connection.execute(
                """
                SELECT prestige FROM brawler_trophy_points
                WHERE player_tag = ? AND brawler_id = ? AND prestige IS NOT NULL
                ORDER BY id DESC LIMIT 1
                """,
                (player_tag, brawler_id),
            ).fetchone()
            if last_known is not None and prestige == last_known["prestige"]:
                continue

        connection.execute(
            """
            INSERT INTO brawler_trophy_points
            (player_tag, brawler_id, brawler_name, recorded_at, trophies, prestige)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (player_tag, brawler_id, name, recorded_at, trophies, prestige),
        )


def save_trophy_points(path: Path, player_tag: str, profile: dict) -> TrophyProgress | None:
    """Ajoute les points qui ont changé et calcule l’écart du compte depuis le départ."""
    trophies = _nonnegative_int(profile.get("trophies"))
    if trophies is None:
        return None
    player_tag = normalize_tag(player_tag)

    with closing(sqlite3.connect(path)) as connection, connection:
        connection.row_factory = sqlite3.Row
        # La comparaison avec le dernier point et les insertions sont indivisibles.
        connection.execute("BEGIN IMMEDIATE")
        for statement in SCHEMA:
            connection.execute(statement)
        recorded_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        latest = connection.execute(
            """
            SELECT id, trophies FROM account_trophy_points
            WHERE player_tag = ? ORDER BY id DESC LIMIT 1
            """,
            (player_tag,),
        ).fetchone()
        if latest is None or trophies != latest["trophies"]:
            latest_id = connection.execute(
                "INSERT INTO account_trophy_points (player_tag, recorded_at, trophies) VALUES (?, ?, ?)",
                (player_tag, recorded_at, trophies),
            ).lastrowid
        else:
            latest_id = latest["id"]

        _save_brawler_points(connection, player_tag, recorded_at, profile.get("brawlers"))
        first = connection.execute(
            """
            SELECT id, trophies, recorded_at FROM account_trophy_points
            WHERE player_tag = ? ORDER BY id LIMIT 1
            """,
            (player_tag,),
        ).fetchone()

    return TrophyProgress(
        delta=trophies - first["trophies"],
        started_at=datetime.fromisoformat(first["recorded_at"]),
        only_baseline=first["id"] == latest_id,
    )
