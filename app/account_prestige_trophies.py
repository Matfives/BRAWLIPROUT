"""Relevés du total de trophées de prestige du joueur configuré."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import normalize_tag
from app.prestige_goals import SQLITE_MAX_INTEGER, TROPHIES_PER_PRESTIGE, cumulative_trophies
from app.trophy_history import (
    AccountTrophyHistory,
    BrawlerTrophyObservation,
    TrophyPoint,
    select_account_trophy_period,
)

CREATE_PRESTIGE_POINTS = """
    CREATE TABLE IF NOT EXISTS account_prestige_trophy_points (
        player_tag TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        trophies INTEGER CHECK (trophies >= 0),
        PRIMARY KEY (player_tag, recorded_at)
    )
"""


@dataclass(frozen=True)
class AccountPrestigeTrophyHistory(AccountTrophyHistory):
    first_complete_at: datetime | None = None
    last_observation: TrophyPoint | None = None


def _previous_observation(
    connection: sqlite3.Connection, player_tag: str, brawler_id: int, recorded_at: str,
    observation: BrawlerTrophyObservation,
) -> BrawlerTrophyObservation | None:
    try:
        row = connection.execute(
            """
            SELECT trophies, prestige FROM brawler_trophy_points
            WHERE player_tag = ? AND brawler_id = ? AND recorded_at < ? AND prestige IS NOT NULL
                AND (trophies != ? OR prestige != ?)
            ORDER BY recorded_at DESC, id DESC LIMIT 1
            """,
            (player_tag, brawler_id, recorded_at, observation.trophies, observation.prestige),
        ).fetchone()
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawler_trophy_points":
            return None
        raise
    return BrawlerTrophyObservation(*row) if row is not None else None


def _prestige_trophy_total(
    connection: sqlite3.Connection, player_tag: str, recorded_at: str, brawlers: object
) -> int | None:
    if not isinstance(brawlers, list):
        return None

    total = 0
    seen = set()
    for brawler in brawlers:
        if not isinstance(brawler, dict):
            return None
        brawler_id = brawler.get("id")
        if type(brawler_id) is not int or not 1 <= brawler_id <= SQLITE_MAX_INTEGER or brawler_id in seen:
            return None
        seen.add(brawler_id)
        trophies, prestige = brawler.get("trophies"), brawler.get("prestigeLevel")
        if not all(type(value) is int and 0 <= value <= SQLITE_MAX_INTEGER for value in (trophies, prestige)):
            return None

        observation = BrawlerTrophyObservation(trophies, prestige)
        cumulative = cumulative_trophies(observation)
        if cumulative is None:
            previous = _previous_observation(connection, player_tag, brawler_id, recorded_at, observation)
            cumulative = cumulative_trophies(observation, previous)
        if cumulative is None:
            return None
        total += max(0, cumulative - TROPHIES_PER_PRESTIGE)
    return total if total <= SQLITE_MAX_INTEGER else None


def save_account_prestige_trophies(
    path: Path, player_tag: str, profile: dict, *, recorded_at: datetime
) -> None:
    date = recorded_at.astimezone(timezone.utc).isoformat(timespec="microseconds")
    player_tag = normalize_tag(player_tag)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(CREATE_PRESTIGE_POINTS)
        total = _prestige_trophy_total(connection, player_tag, date, profile.get("brawlers"))
        connection.execute(
            """
            INSERT INTO account_prestige_trophy_points (player_tag, recorded_at, trophies) VALUES (?, ?, ?)
            ON CONFLICT (player_tag, recorded_at) DO NOTHING
            """,
            (player_tag, date, total),
        )


def read_account_prestige_trophy_history(
    path: Path, player_tag: str, *, days: int | None = 7, now: datetime | None = None
) -> AccountPrestigeTrophyHistory:
    if not path.is_file():
        return AccountPrestigeTrophyHistory()
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        try:
            rows = connection.execute(
                """
                SELECT recorded_at, trophies FROM account_prestige_trophy_points
                WHERE player_tag = ? ORDER BY recorded_at
                """,
                (normalize_tag(player_tag),),
            ).fetchall()
        except sqlite3.OperationalError as error:
            # L'ancien suivi ne conservait que les changements, sans la liste complète du profil.
            if str(error) == "no such table: account_prestige_trophy_points":
                return AccountPrestigeTrophyHistory()
            raise

    points = tuple(TrophyPoint(datetime.fromisoformat(date), trophies) for date, trophies in rows)
    history = select_account_trophy_period(points, days=days, now=now)
    return AccountPrestigeTrophyHistory(
        points=history.points,
        variation=history.variation,
        first_complete_at=next((point.recorded_at for point in points if point.trophies is not None), None),
        last_observation=points[-1] if points else None,
    )
