"""Relevés locaux des trophées du compte et de ses brawlers."""

import sqlite3
from collections.abc import Iterator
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


@dataclass(frozen=True)
class TrophyPoint:
    recorded_at: datetime
    trophies: int | None


@dataclass(frozen=True)
class TrophyVariation:
    delta: int | None = None
    since: datetime | None = None
    first_reading: bool = False


@dataclass(frozen=True)
class AccountTrophyHistory:
    points: tuple[TrophyPoint, ...] = ()
    variation: TrophyVariation = TrophyVariation()
    coverage: str = ""

    @property
    def latest(self) -> TrophyPoint | None:
        return next((point for point in reversed(self.points) if point.trophies is not None), None)


@dataclass(frozen=True)
class BrawlerTrophyPoint(TrophyPoint):
    reached_prestige: int | None = None


@dataclass(frozen=True)
class BrawlerHistory:
    points: tuple[BrawlerTrophyPoint, ...] = ()
    progress: BrawlerProgress | None = None


@dataclass(frozen=True)
class BrawlerTrophyObservation:
    trophies: int | None
    prestige: int | None


@dataclass(frozen=True)
class DatedBrawlerTrophyObservation:
    recorded_at: datetime
    observation: BrawlerTrophyObservation


@dataclass(frozen=True)
class BrawlerTrophyObservations:
    latest: BrawlerTrophyObservation
    last_known: BrawlerTrophyObservation | None
    previous_known: BrawlerTrophyObservation | None
    timeline: tuple[DatedBrawlerTrophyObservation, ...] = ()
    brawler_name: str | None = None


def _reference_index(points: list[sqlite3.Row], cutoff: str | None) -> int | None:
    if cutoff is None:
        return None
    return next((i for i in range(len(points) - 1, -1, -1) if points[i]["recorded_at"] <= cutoff), None)


def _brawler_period(
    points: list[sqlite3.Row], cutoff: str | None, *, day=None
) -> tuple[BrawlerProgress, int, dict[int, int]]:
    if len(points) == 1:
        return BrawlerProgress(), 0, {}

    baseline_index = _reference_index(points, day.start.isoformat(timespec="microseconds") if day else cutoff)
    if day and (baseline_index == len(points) - 1 or points[0]["recorded_at"] == points[-1]["recorded_at"]):
        return BrawlerProgress(), baseline_index or 0, {}
    since = None
    if baseline_index is None:
        baseline_index = 0
        since = datetime.fromisoformat(points[0]["recorded_at"])

    baseline = points[baseline_index]
    previous_prestige = next(
        (point["prestige"] for point in reversed(points[:baseline_index + 1]) if point["prestige"] is not None),
        None,
    )
    previous_index = baseline_index
    resets = {}
    reached_prestige = None
    for index in range(baseline_index + 1, len(points)):
        point = points[index]
        prestige = point["prestige"]
        if prestige is None:
            continue
        # On ne déduit une remise à zéro que de deux niveaux confirmés et d'une baisse du compteur.
        if (
            previous_prestige is not None
            and prestige > previous_prestige
            and point["trophies"] < points[previous_index]["trophies"]
        ):
            reached_prestige = prestige
            # Le compteur bas a parfois été observé avant que le nouveau niveau soit renseigné.
            reset_index = next(
                i for i in range(previous_index + 1, index + 1) if points[i]["trophies"] <= point["trophies"]
            )
            resets[reset_index] = prestige
        previous_prestige = prestige
        previous_index = index

    delta = points[-1]["trophies"] - baseline["trophies"] if reached_prestige is None else None
    return BrawlerProgress(delta=delta, since=since, reached_prestige=reached_prestige), baseline_index, resets


def _read_brawler_rows(
    path: Path, player_tag: str, brawler_ids: tuple[int, ...] | None = None, *, day=None
) -> Iterator[sqlite3.Row]:
    if brawler_ids == () or not path.is_file():
        return
    criteria = "player_tag = ?"
    parameters = (normalize_tag(player_tag),)
    if brawler_ids is not None:
        placeholders = ", ".join("?" for _ in brawler_ids)
        criteria += f" AND brawler_id IN ({placeholders})"
        parameters += brawler_ids
    if day:
        # Conserver les références de prestige, mais seulement pour les brawlers observés du jour.
        criteria += """ AND recorded_at <= ? AND brawler_id IN (
            SELECT brawler_id FROM brawler_trophy_points
            WHERE player_tag = ? AND recorded_at BETWEEN ? AND ?)"""
        lo, hi = (t.isoformat(timespec="microseconds") for t in day.window)
        parameters += (hi, normalize_tag(player_tag), lo, hi)
    uri = path.resolve().as_uri() + "?mode=ro"

    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute(
                f"""
                SELECT brawler_id, brawler_name, recorded_at, trophies, prestige
                FROM brawler_trophy_points
                WHERE {criteria}
                ORDER BY brawler_id, recorded_at, id
                """,
                parameters,
            )
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: brawler_trophy_points":
                return  # Une ancienne archive peut ne contenir que les parties.
            raise
        yield from rows


def _cutoff(days: int, now: datetime | None) -> str:
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return (now_utc - timedelta(days=days)).isoformat(timespec="microseconds")


def select_account_trophy_period(
    points: tuple[TrophyPoint, ...], *, days: int | None = 7, now: datetime | None = None,
    cutoff: datetime | None = None,
) -> AccountTrophyHistory:
    if now is not None:
        points = tuple(point for point in points if point.recorded_at <= now)
    complete = [index for index, point in enumerate(points) if point.trophies is not None]
    if not complete:
        return AccountTrophyHistory()

    reference = None
    if cutoff is None and days is not None:
        cutoff = (now or datetime.now(timezone.utc)).astimezone(timezone.utc) - timedelta(days=days)
    if cutoff is not None:
        reference = next((i for i in reversed(complete) if points[i].recorded_at <= cutoff), None)
    start = reference if reference is not None else complete[0]
    end = complete[-1]
    variation = TrophyVariation(first_reading=len(complete) == 1)
    first, last = points[start], points[end]
    if first.recorded_at < last.recorded_at and first.trophies is not None and last.trophies is not None:
        variation = TrophyVariation(
            delta=last.trophies - first.trophies,
            since=first.recorded_at if reference is None else None,
        )
    coverage = ""
    if cutoff is not None:
        if last.recorded_at < cutoff:
            coverage = "Aucun relevé complet sur la période"
        elif first.recorded_at > cutoff:
            coverage = "Période partielle"
        elif first.recorded_at < cutoff:
            coverage = "Référence antérieure à la période"
    return AccountTrophyHistory(points[start:], variation, coverage)


def read_account_trophy_history(
    path: Path, player_tag: str, *, days: int | None = 7, now: datetime | None = None
) -> AccountTrophyHistory:
    """Lit les relevés du compte et conserve le relevé de référence à sa date réelle."""
    if not path.is_file():
        return AccountTrophyHistory()
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute(
                """
                SELECT recorded_at, trophies FROM account_trophy_points
                WHERE player_tag = ? ORDER BY recorded_at, id
                """,
                (normalize_tag(player_tag),),
            ).fetchall()
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: account_trophy_points":
                return AccountTrophyHistory()
            raise

    points = tuple(TrophyPoint(datetime.fromisoformat(row["recorded_at"]), row["trophies"]) for row in rows)
    return select_account_trophy_period(points, days=days, now=now)


def read_brawler_progress(
    path: Path, player_tag: str, *, now: datetime | None = None
) -> dict[int, BrawlerProgress]:
    """Lit en une requête les relevés du joueur et calcule les écarts par ID."""
    cutoff = _cutoff(7, now)
    rows = _read_brawler_rows(path, player_tag)
    progress_by_id = {}
    for brawler_id, points in groupby(rows, key=lambda row: row["brawler_id"]):
        progress, _, _ = _brawler_period(list(points), cutoff)
        progress_by_id[brawler_id] = progress
    return progress_by_id


def daily_brawlers(path, tag, day):
    rows = _read_brawler_rows(path, tag, day=day)
    results = []
    for ident, group in groupby(rows, key=lambda row: row["brawler_id"]):
        points = list(group)
        progress, index, _ = _brawler_period(points, None, day=day)
        results.append(dict(id=ident, name=points[-1]["brawler_name"] or str(ident), progress=progress,
                            first=datetime.fromisoformat(points[index]["recorded_at"]),
                            last=datetime.fromisoformat(points[-1]["recorded_at"])))
    return sorted(results, key=lambda r: (r["progress"].delta is None, -(r["progress"].delta or 0), r["id"]))


def read_brawler_history(
    path: Path, player_tag: str, brawler_id: int, *, days: int | None = 7, now: datetime | None = None, day=None
) -> BrawlerHistory:
    """Renvoie les relevés de la période, avec le relevé de référence pour l'écart."""
    points = list(_read_brawler_rows(path, player_tag, (brawler_id,), day=day))
    if not points:
        return BrawlerHistory()
    cutoff = _cutoff(days, now) if days is not None else None
    progress, baseline, resets = _brawler_period(points, cutoff, day=day)
    return BrawlerHistory(
        points=tuple(
            BrawlerTrophyPoint(datetime.fromisoformat(point["recorded_at"]), point["trophies"], resets.get(index))
            for index, point in enumerate(points[baseline:], start=baseline)
        ),
        progress=progress,
    )


def _read_brawler_trophy_observations(
    rows: Iterator[sqlite3.Row], *, with_timeline: bool
) -> dict[int, BrawlerTrophyObservations]:
    observations = {}
    for selected_id, points in groupby(rows, key=lambda row: row["brawler_id"]):
        last_known = previous_known = None
        brawler_name = None
        timeline = []
        for point in points:
            brawler_name = point["brawler_name"] or brawler_name
            latest = BrawlerTrophyObservation(point["trophies"], point["prestige"])
            if latest.prestige is not None and latest != last_known:
                previous_known, last_known = last_known, latest
            if with_timeline:
                timeline.append(DatedBrawlerTrophyObservation(datetime.fromisoformat(point["recorded_at"]), latest))
        observations[selected_id] = BrawlerTrophyObservations(
            latest, last_known, previous_known, tuple(timeline), brawler_name,
        )
    return observations


def read_brawler_trophy_observations(
    path: Path, player_tag: str, brawler_id: int | None = None
) -> dict[int, BrawlerTrophyObservations]:
    """Lit le dernier relevé et les deux derniers relevés au prestige connu par brawler."""
    rows = _read_brawler_rows(path, player_tag, (brawler_id,) if brawler_id is not None else None)
    return _read_brawler_trophy_observations(rows, with_timeline=False)


def read_brawler_trophy_timelines(
    path: Path, player_tag: str, brawler_ids: tuple[int, ...] | None = None
) -> dict[int, BrawlerTrophyObservations]:
    """Charge en une lecture SQLite les relevés du joueur, avec une sélection d'IDs facultative."""
    return _read_brawler_trophy_observations(_read_brawler_rows(path, player_tag, brawler_ids), with_timeline=True)


def read_brawler_prestiges(path: Path, player_tag: str, brawler_id: int | None = None) -> dict[int, int]:
    """Renvoie le dernier prestige renseigné de chaque brawler lu."""
    return {
        row["brawler_id"]: row["prestige"]
        for row in _read_brawler_rows(path, player_tag, (brawler_id,) if brawler_id is not None else None)
        if row["prestige"] is not None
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
