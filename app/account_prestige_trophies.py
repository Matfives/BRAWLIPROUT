"""Calcul et relevés des trophées gagnés après le premier prestige."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import normalize_tag
from app.trophy_history import (
    AccountTrophyHistory,
    TrophyPoint,
    select_account_trophy_period,
)

SQLITE_MAX_INTEGER = 2**63 - 1
TROPHIES_PER_PRESTIGE = 1_000

CREATE_PRESTIGE_POINTS = """
    CREATE TABLE IF NOT EXISTS account_prestige_trophy_points_v2 (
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


def prestige_trophy_total(profile: dict) -> int | None:
    """Additionne les compteurs de prestige confirmés du profil."""
    brawlers = profile.get("brawlers")
    if not isinstance(brawlers, list):
        return None

    total = 0
    has_observation = not brawlers
    seen = set()
    for brawler in brawlers:
        if not isinstance(brawler, dict):
            return None
        brawler_id = brawler.get("id")
        if type(brawler_id) is not int or not 1 <= brawler_id <= SQLITE_MAX_INTEGER or brawler_id in seen:
            return None
        seen.add(brawler_id)
        prestige = brawler.get("prestigeLevel")
        if prestige is None:
            continue
        if type(prestige) is not int or not 0 <= prestige <= SQLITE_MAX_INTEGER:
            return None
        has_observation = True
        if prestige == 0:
            continue

        trophies = brawler.get("trophies")
        if type(trophies) is not int or not 0 <= trophies <= SQLITE_MAX_INTEGER:
            return None

        # Ramène le compteur du palier et le cumul de carrière au cumul de prestige.
        career_floor = prestige * TROPHIES_PER_PRESTIGE
        if trophies < TROPHIES_PER_PRESTIGE:
            trophies += career_floor - TROPHIES_PER_PRESTIGE
        elif trophies >= career_floor:
            trophies -= TROPHIES_PER_PRESTIGE
        total += trophies
    return total if has_observation and total <= SQLITE_MAX_INTEGER else None


def save_account_prestige_trophies(
    path: Path, player_tag: str, profile: dict, *, recorded_at: datetime
) -> None:
    date = recorded_at.astimezone(timezone.utc).isoformat(timespec="microseconds")
    player_tag = normalize_tag(player_tag)
    total = prestige_trophy_total(profile)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(CREATE_PRESTIGE_POINTS)
        connection.execute(
            """
            INSERT INTO account_prestige_trophy_points_v2 (player_tag, recorded_at, trophies) VALUES (?, ?, ?)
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
                SELECT recorded_at, trophies FROM account_prestige_trophy_points_v2
                WHERE player_tag = ? ORDER BY recorded_at
                """,
                (normalize_tag(player_tag),),
            ).fetchall()
        except sqlite3.OperationalError as error:
            # Les anciens totaux n'ont pas la liste complète du profil à leur date.
            if str(error) == "no such table: account_prestige_trophy_points_v2":
                return AccountPrestigeTrophyHistory()
            raise

    points = tuple(TrophyPoint(datetime.fromisoformat(date), trophies) for date, trophies in rows)
    if now is not None:
        points = tuple(point for point in points if point.recorded_at <= now)
    history = select_account_trophy_period(points, days=days, now=now)
    return AccountPrestigeTrophyHistory(
        points=history.points,
        variation=history.variation,
        coverage=history.coverage,
        first_complete_at=next((point.recorded_at for point in points if point.trophies is not None), None),
        last_observation=points[-1] if points else None,
    )
