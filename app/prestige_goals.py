"""Objectifs de prestige du joueur, conservés dans l'archive SQLite."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.accounts import _begin_account_scope_write
from app.config import normalize_tag
from app.trophy_history import (
    BrawlerTrophyObservation,
    BrawlerTrophyPoint,
    DatedBrawlerTrophyObservation,
    TrophyVariation,
)

SQLITE_MAX_INTEGER = 2**63 - 1
TROPHIES_PER_PRESTIGE = 1_000

GOAL_COLUMNS = """
    player_tag TEXT NOT NULL,
    brawler_id INTEGER NOT NULL CHECK (brawler_id > 0),
    brawler_name TEXT NOT NULL,
    target_prestige INTEGER NOT NULL CHECK (target_prestige > 0),
    created_at TEXT NOT NULL,
    reached INTEGER NOT NULL DEFAULT 0 CHECK (reached IN (0, 1))
"""

CREATE_GOALS = f"""
    CREATE TABLE IF NOT EXISTS prestige_goals (
        {GOAL_COLUMNS},
        PRIMARY KEY (player_tag, brawler_id)
    )
"""
CREATE_ACCOUNT_GOALS = f"""
    CREATE TABLE IF NOT EXISTS account_prestige_goals (
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        {GOAL_COLUMNS},
        PRIMARY KEY (account_id, player_tag, brawler_id)
    );
    CREATE INDEX IF NOT EXISTS account_goals_pending_by_tag
        ON account_prestige_goals (player_tag, brawler_id, target_prestige) WHERE reached = 0;
"""


@dataclass(frozen=True)
class PrestigeGoal:
    brawler_id: int
    brawler_name: str
    target_prestige: int
    created_at: datetime
    reached: bool

    @property
    def target_trophies(self) -> int:
        return self.target_prestige * TROPHIES_PER_PRESTIGE

    def is_reached(self, current_prestige: int | None) -> bool:
        return self.reached or (current_prestige is not None and current_prestige >= self.target_prestige)


@dataclass(frozen=True)
class PrestigeGoalProgress:
    percent: int
    trophies_remaining: int
    awaiting_confirmation: bool = False


@dataclass(frozen=True)
class PrestigeGoalHistory:
    points: tuple[BrawlerTrophyPoint, ...] = ()
    variation: TrophyVariation = TrophyVariation()


def cumulative_trophies(
    observation: BrawlerTrophyObservation, previous: BrawlerTrophyObservation | None = None
) -> int | None:
    trophies, prestige = observation.trophies, observation.prestige
    if type(trophies) is not int or type(prestige) is not int or trophies < 0 or prestige < 0:
        return None

    floor = prestige * TROPHIES_PER_PRESTIGE
    ceiling = floor + TROPHIES_PER_PRESTIGE
    within_level = trophies <= TROPHIES_PER_PRESTIGE
    already_cumulative = floor <= trophies <= ceiling
    if prestige and within_level and already_cumulative:
        # Au prestige 1, 1 000 peut représenter le début du palier ou sa fin.
        if previous is None or previous.prestige != prestige or type(previous.trophies) is not int:
            return None
        if 0 <= previous.trophies < TROPHIES_PER_PRESTIGE:
            return floor + trophies
        return trophies if floor < previous.trophies <= ceiling else None
    if within_level:
        return floor + trophies
    return trophies if already_cumulative else None


def calculate_goal_progress(
    goal: PrestigeGoal,
    observation: BrawlerTrophyObservation | None,
    *,
    current_prestige: int | None,
    previous: BrawlerTrophyObservation | None = None,
) -> PrestigeGoalProgress | None:
    if goal.is_reached(current_prestige):
        return PrestigeGoalProgress(100, 0)
    if observation is None:
        return None
    cumulative = cumulative_trophies(observation, previous)
    if cumulative is None:
        return None

    remaining = max(goal.target_trophies - cumulative, 0)
    percent = 100 * (goal.target_trophies - remaining) // goal.target_trophies
    return PrestigeGoalProgress(percent, remaining, awaiting_confirmation=remaining == 0)


def calculate_goal_history(
    timeline: tuple[DatedBrawlerTrophyObservation, ...], *, days: int | None = 7, now: datetime | None = None, day=None
) -> PrestigeGoalHistory:
    if not timeline:
        return PrestigeGoalHistory()

    last_known = previous_known = None
    points = []
    for entry in timeline:
        observation = entry.observation
        if observation.prestige is not None and observation != last_known:
            previous_known, last_known = last_known, observation
        total = cumulative_trophies(observation, previous_known)
        points.append(BrawlerTrophyPoint(entry.recorded_at, total))

    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days) if days is not None else None
    if day:
        cutoff = day.start
        points = [p for p in points if p.recorded_at <= day.end]
        if not points or points[-1].recorded_at < cutoff:
            return PrestigeGoalHistory()
    baseline = None
    if cutoff is not None:
        baseline = next((i for i in range(len(points) - 1, -1, -1) if points[i].recorded_at <= cutoff), None)
    selected = tuple(points[baseline if baseline is not None else 0:])
    start, end = selected[0], selected[-1]

    variation = TrophyVariation()
    if len(points) == 1 and start.trophies is not None:
        variation = TrophyVariation(first_reading=True)
    elif len(selected) > 1 and start.trophies is not None and end.trophies is not None:
        variation = TrophyVariation(end.trophies - start.trophies, start.recorded_at if baseline is None else None)
    return PrestigeGoalHistory(selected, variation)


def _goal_owner(player_tag: str, account_id: int | None):
    tag = normalize_tag(player_tag)
    if account_id is None:
        return "prestige_goals", {"player_tag": tag}
    return "account_prestige_goals", {"account_id": account_id, "player_tag": tag}


def _where(parameters: dict) -> str:
    return " AND ".join(f"{key} = :{key}" for key in parameters)


def save_prestige_goal(
    path: Path, player_tag: str, brawler_id: int, brawler_name: str, target_prestige: int,
    *, account_id: int | None = None, session_token: str | None = None,
) -> None:
    if type(brawler_id) is not int or not 1 <= brawler_id <= SQLITE_MAX_INTEGER:
        raise ValueError("ID de brawler invalide.")
    if type(target_prestige) is not int or not 1 <= target_prestige <= SQLITE_MAX_INTEGER:
        raise ValueError("Le prestige cible doit être un entier positif.")

    table, owner = _goal_owner(player_tag, account_id)
    key = {**owner, "brawler_id": brawler_id}
    name = brawler_name.strip() or f"Brawler #{brawler_id}"
    created_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    values = {**key, "brawler_name": name, "target_prestige": target_prestige, "created_at": created_at}
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(CREATE_ACCOUNT_GOALS if account_id is not None else CREATE_GOALS)
        if account_id is not None and session_token is not None:
            _begin_account_scope_write(connection, session_token, account_id, owner["player_tag"])
        # La mise à jour conserve la date de création. Deux soumissions suivent la même clé.
        connection.execute(
            f"""
            INSERT INTO {table} ({", ".join(values)})
            VALUES ({", ".join(f":{column}" for column in values)})
            ON CONFLICT ({", ".join(key)}) DO UPDATE SET
                brawler_name = excluded.brawler_name,
                reached = CASE WHEN target_prestige = excluded.target_prestige THEN reached ELSE 0 END,
                target_prestige = excluded.target_prestige
            """,
            values,
        )


def read_prestige_goals(
    path: Path, player_tag: str, *, brawler_id: int | None = None, account_id: int | None = None,
) -> list[PrestigeGoal]:
    if not path.is_file():
        return []
    table, parameters = _goal_owner(player_tag, account_id)
    if brawler_id is not None:
        parameters["brawler_id"] = brawler_id

    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        try:
            rows = connection.execute(
                f"""
                SELECT brawler_id, brawler_name, target_prestige, created_at, reached
                FROM {table} WHERE {_where(parameters)}
                ORDER BY created_at, brawler_id
                """,
                parameters,
            )
        except sqlite3.OperationalError as error:
            if str(error) == f"no such table: {table}":
                return []
            raise
        return [
            PrestigeGoal(brawler_id, name, target, datetime.fromisoformat(created_at), bool(reached))
            for brawler_id, name, target, created_at, reached in rows
        ]


def mark_reached_goals(path: Path, player_tag: str, profile: dict, *, account_goals: bool = False) -> None:
    brawlers = profile.get("brawlers")
    if not path.is_file() or not isinstance(brawlers, list):
        return

    player_tag = normalize_tag(player_tag)
    observations = []
    for brawler in brawlers:
        if not isinstance(brawler, dict):
            continue
        brawler_id, prestige = brawler.get("id"), brawler.get("prestigeLevel")
        if type(brawler_id) is int and type(prestige) is int and 1 <= brawler_id <= SQLITE_MAX_INTEGER and 1 <= prestige <= SQLITE_MAX_INTEGER:
            observations.append((player_tag, brawler_id, prestige))
    if not observations:
        return

    table = "account_prestige_goals" if account_goals else "prestige_goals"
    uri = path.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
        try:
            connection.executemany(
                f"""
                UPDATE {table} SET reached = 1
                WHERE player_tag = ? AND brawler_id = ? AND target_prestige <= ? AND reached = 0
                """,
                observations,
            )
        except sqlite3.OperationalError as error:
            if str(error) != f"no such table: {table}":
                raise


def remove_prestige_goal(
    path: Path, player_tag: str, brawler_id: int, *, account_id: int | None = None, session_token: str | None = None,
) -> None:
    if not path.is_file():
        return
    table, parameters = _goal_owner(player_tag, account_id)
    parameters["brawler_id"] = brawler_id
    uri = path.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
        if account_id is not None and session_token is not None:
            _begin_account_scope_write(connection, session_token, account_id, parameters["player_tag"])
        try:
            connection.execute(f"DELETE FROM {table} WHERE {_where(parameters)}", parameters)
        except sqlite3.OperationalError as error:
            if str(error) != f"no such table: {table}":
                raise
