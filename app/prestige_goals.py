"""Objectifs de prestige du joueur, conservés dans l'archive SQLite."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import normalize_tag
from app.trophy_history import BrawlerTrophyObservation, BrawlerTrophyPoint, DatedBrawlerTrophyObservation

SQLITE_MAX_INTEGER = 2**63 - 1
TROPHIES_PER_PRESTIGE = 1_000

CREATE_GOALS = """
    CREATE TABLE IF NOT EXISTS prestige_goals (
        player_tag TEXT NOT NULL,
        brawler_id INTEGER NOT NULL CHECK (brawler_id > 0),
        brawler_name TEXT NOT NULL,
        target_prestige INTEGER NOT NULL CHECK (target_prestige > 0),
        created_at TEXT NOT NULL,
        reached INTEGER NOT NULL DEFAULT 0 CHECK (reached IN (0, 1)),
        PRIMARY KEY (player_tag, brawler_id)
    )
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
class PrestigeGoalVariation:
    delta: int | None = None
    since: datetime | None = None
    first_reading: bool = False


@dataclass(frozen=True)
class PrestigeGoalHistory:
    points: tuple[BrawlerTrophyPoint, ...] = ()
    variation: PrestigeGoalVariation = PrestigeGoalVariation()


def _cumulative_trophies(
    observation: BrawlerTrophyObservation, previous: BrawlerTrophyObservation | None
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
    cumulative = _cumulative_trophies(observation, previous)
    if cumulative is None:
        return None

    remaining = max(goal.target_trophies - cumulative, 0)
    percent = 100 * (goal.target_trophies - remaining) // goal.target_trophies
    return PrestigeGoalProgress(percent, remaining, awaiting_confirmation=remaining == 0)


def calculate_goal_history(
    timeline: tuple[DatedBrawlerTrophyObservation, ...], *, days: int | None = 7, now: datetime | None = None
) -> PrestigeGoalHistory:
    if not timeline:
        return PrestigeGoalHistory()

    last_known = previous_known = None
    points = []
    for entry in timeline:
        observation = entry.observation
        if observation.prestige is not None and observation != last_known:
            previous_known, last_known = last_known, observation
        total = _cumulative_trophies(observation, previous_known)
        points.append(BrawlerTrophyPoint(entry.recorded_at, total))

    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days) if days is not None else None
    baseline = None
    if cutoff is not None:
        baseline = next((i for i in range(len(points) - 1, -1, -1) if points[i].recorded_at <= cutoff), None)
    selected = tuple(points[baseline if baseline is not None else 0:])
    start, end = selected[0], selected[-1]

    variation = PrestigeGoalVariation()
    if len(points) == 1 and start.trophies is not None:
        variation = PrestigeGoalVariation(first_reading=True)
    elif len(selected) > 1 and start.trophies is not None and end.trophies is not None:
        variation = PrestigeGoalVariation(end.trophies - start.trophies, start.recorded_at if baseline is None else None)
    return PrestigeGoalHistory(selected, variation)


def save_prestige_goal(
    path: Path, player_tag: str, brawler_id: int, brawler_name: str, target_prestige: int
) -> None:
    if type(brawler_id) is not int or not 1 <= brawler_id <= SQLITE_MAX_INTEGER:
        raise ValueError("ID de brawler invalide.")
    if type(target_prestige) is not int or not 1 <= target_prestige <= SQLITE_MAX_INTEGER:
        raise ValueError("Le prestige cible doit être un entier positif.")

    player_tag = normalize_tag(player_tag)
    name = brawler_name.strip() or f"Brawler #{brawler_id}"
    created_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(CREATE_GOALS)
        # La mise à jour conserve la date de création. Deux soumissions suivent la même clé.
        connection.execute(
            """
            INSERT INTO prestige_goals (player_tag, brawler_id, brawler_name, target_prestige, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (player_tag, brawler_id) DO UPDATE SET
                brawler_name = excluded.brawler_name,
                reached = CASE WHEN target_prestige = excluded.target_prestige THEN reached ELSE 0 END,
                target_prestige = excluded.target_prestige
            """,
            (player_tag, brawler_id, name, target_prestige, created_at),
        )


def read_prestige_goals(path: Path, player_tag: str, *, brawler_id: int | None = None) -> list[PrestigeGoal]:
    if not path.is_file():
        return []
    where = "player_tag = ?"
    parameters = (normalize_tag(player_tag),)
    if brawler_id is not None:
        where += " AND brawler_id = ?"
        parameters += (brawler_id,)

    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        try:
            rows = connection.execute(
                f"""
                SELECT brawler_id, brawler_name, target_prestige, created_at, reached
                FROM prestige_goals WHERE {where}
                ORDER BY created_at, brawler_id
                """,
                parameters,
            )
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: prestige_goals":
                return []
            raise
        return [
            PrestigeGoal(brawler_id, name, target, datetime.fromisoformat(created_at), bool(reached))
            for brawler_id, name, target, created_at, reached in rows
        ]


def mark_reached_goals(path: Path, player_tag: str, profile: dict) -> None:
    brawlers = profile.get("brawlers")
    if not isinstance(brawlers, list):
        return

    player_tag = normalize_tag(player_tag)
    pending = {
        goal.brawler_id: goal.target_prestige
        for goal in read_prestige_goals(path, player_tag)
        if not goal.reached
    }
    if not pending:
        return

    reached = []
    for brawler in brawlers:
        if not isinstance(brawler, dict):
            continue
        brawler_id, prestige = brawler.get("id"), brawler.get("prestigeLevel")
        if type(brawler_id) is int and type(prestige) is int and brawler_id in pending:
            target = pending[brawler_id]
            if prestige >= target:
                reached.append((player_tag, brawler_id, target))
    if not reached:
        return

    uri = path.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
        connection.executemany(
            "UPDATE prestige_goals SET reached = 1 WHERE player_tag = ? AND brawler_id = ? AND target_prestige = ?",
            reached,
        )


def remove_prestige_goal(path: Path, player_tag: str, brawler_id: int) -> None:
    if not path.is_file():
        return
    uri = path.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
        try:
            connection.execute(
                "DELETE FROM prestige_goals WHERE player_tag = ? AND brawler_id = ?",
                (normalize_tag(player_tag), brawler_id),
            )
        except sqlite3.OperationalError as error:
            if str(error) != "no such table: prestige_goals":
                raise
