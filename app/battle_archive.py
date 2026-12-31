"""Archive locale des objets du journal, séparée par tag de joueur."""

import json
import sqlite3
from dataclasses import dataclass
from collections import Counter
from collections.abc import Callable, Generator
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from app.battle_participants import player_brawler_groups
from app.battle_stats import BattleResults, battle_outcome
from app.battle_time import parse_battle_time
from app.battle_types import is_trophy_battle
from app.brawler_catalog import brawler_name_key, catalog_names
from app.config import normalize_tag

BRAWLER_HISTORY_LIMIT = 10
RANKED_HISTORY_LIMIT = 20
RANKED_BATTLE_TYPES = ("soloRanked", "teamRanked")

CREATE_BATTLES = """
    CREATE TABLE IF NOT EXISTS battles (
        player_tag TEXT NOT NULL,
        battle_key TEXT NOT NULL,
        battle_time TEXT,
        payload TEXT NOT NULL,
        archived_at INTEGER,
        PRIMARY KEY (player_tag, battle_key)
    )
"""


def _record(player_tag: str, item: dict) -> tuple[str, str, str | None, str]:
    payload = json.dumps(item, sort_keys=True, separators=(",", ":"))
    date = parse_battle_time(item.get("battleTime"))
    battle_time = date.isoformat(timespec="microseconds") if date is not None else None
    if battle_time is not None:
        key = f"time:{battle_time}"
    else:
        # Sans horodatage exploitable, on reconnaît les objets JSON identiques.
        key = f"json:{sha256(payload.encode('utf-8')).hexdigest()}"
    return player_tag, key, battle_time, payload


def _count(connection: sqlite3.Connection, player_tag: str) -> int:
    return connection.execute(
        "SELECT COUNT(*) FROM battles WHERE player_tag = ?", (player_tag,)
    ).fetchone()[0]


@dataclass
class ArchiveWrite:
    inserted: int = 0
    duplicates: int = 0


def save_battles(path: Path, player_tag: str, items: list, write: ArchiveWrite | None = None) -> int:
    """Enregistre tout le lot dans une transaction et renvoie le total du joueur."""
    player_tag = normalize_tag(player_tag)
    archived_at = int(datetime.now(timezone.utc).timestamp())
    records = [(*_record(player_tag, item), archived_at) for item in items if isinstance(item, dict)]
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(CREATE_BATTLES)
        if "archived_at" not in {row[1] for row in connection.execute("PRAGMA table_info(battles)")}:
            connection.execute("ALTER TABLE battles ADD COLUMN archived_at INTEGER")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS battles_archived_at ON battles(archived_at) WHERE archived_at IS NOT NULL"
        )
        connection.execute("CREATE INDEX IF NOT EXISTS battles_played_at ON battles(battle_time)")
        saved = connection.executemany(
            """
            INSERT INTO battles (player_tag, battle_key, battle_time, payload, archived_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (player_tag, battle_key) DO NOTHING
            """,
            records,
        )
        total = _count(connection, player_tag)
    if write is not None:
        write.inserted = saved.rowcount
        write.duplicates = len(records) - saved.rowcount
    return total


def read_archive(path: Path, player_tag: str) -> tuple[int, list[dict]]:
    """Lit le total et les cinq dernières parties sans contacter l'API."""
    player_tag = normalize_tag(player_tag)
    if not path.is_file():
        return 0, []
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
        connection.execute("BEGIN")  # Le total et les parties proviennent du même état de la base.
        try:
            count = _count(connection, player_tag)
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: battles":
                return 0, []
            raise
        rows = connection.execute(
            """
            SELECT payload FROM battles WHERE player_tag = ?
            ORDER BY battle_time DESC, rowid DESC
            LIMIT 5
            """,
            (player_tag,),
        ).fetchall()
    return count, [json.loads(payload) for (payload,) in rows]


def _played_brawler(item: dict, player_tag: str, brawler_id: int, names: set[str]) -> bool:
    battle = item.get("battle")
    if not isinstance(battle, dict):
        return False
    for group in player_brawler_groups(battle, player_tag):
        for brawler in group:
            entry_id = brawler.get("id")
            if type(entry_id) is int and entry_id == brawler_id:
                return True
            # Certains anciens objets ne contiennent que le nom de la sélection.
            entry_name = brawler.get("name")
            if entry_id is None and isinstance(entry_name, str) and brawler_name_key(entry_name) in names:
                return True
    return False


def _iter_matching_battles(
    path: Path, player_tag: str, matches_battle: Callable[[dict], bool], limit: int | None,
    *, window: tuple[datetime, datetime] | None = None,
) -> Generator[dict, None, None]:
    if not path.is_file():
        return
    criteria = "player_tag = ?"
    parameters = (player_tag,)
    if window is not None:
        criteria += " AND battle_key BETWEEN ? AND ?"
        parameters += tuple("time:" + date.astimezone(timezone.utc).isoformat(timespec="microseconds") for date in window)
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        try:
            rows = connection.execute(
                f"""
                SELECT payload FROM battles WHERE {criteria}
                ORDER BY battle_time DESC, rowid DESC
                """,
                parameters,
            )
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: battles":
                return
            raise

        # La limite s'applique aux matchs correspondants, pas aux premières lignes.
        matched = 0
        for (payload,) in rows:
            item = json.loads(payload)
            if not isinstance(item, dict):
                raise ValueError("Une partie archivée doit être un objet JSON.")
            if matches_battle(item):
                yield item
                matched += 1
                if matched == limit:
                    break


def _brawler_names(brawler_id: int, brawler_name: str) -> set[str]:
    return {key for name in (brawler_name, *catalog_names(brawler_id)) if (key := brawler_name_key(name))}


def _iter_brawler_battles(
    path: Path, player_tag: str, brawler_id: int, brawler_name: str, *, limit: int | None, window=None
) -> Generator[dict, None, None]:
    player_tag = normalize_tag(player_tag)
    names = _brawler_names(brawler_id, brawler_name)
    return _iter_matching_battles(
        path, player_tag, lambda item: _played_brawler(item, player_tag, brawler_id, names), limit=limit, window=window
    )


def read_brawler_battles(
    path: Path, player_tag: str, brawler_id: int, brawler_name: str = ""
) -> list[dict]:
    """Lit jusqu'à dix matchs du joueur avec ce brawler, du plus récent au plus ancien."""
    return list(_iter_brawler_battles(path, player_tag, brawler_id, brawler_name, limit=BRAWLER_HISTORY_LIMIT))


def read_brawler_battle_summary(
    path: Path, player_tag: str, brawler_id: int, brawler_name: str = "", *, window=None
) -> tuple[int, list[dict]]:
    """Lit le total à trophées et les dix derniers matchs du brawler dans la même archive."""
    trophy_count = 0
    recent = []
    with closing(_iter_brawler_battles(path, player_tag, brawler_id, brawler_name, limit=None, window=window)) as matches:
        for item in matches:
            if len(recent) < BRAWLER_HISTORY_LIMIT:
                recent.append(item)
            if is_trophy_battle(item):
                trophy_count += 1
    return trophy_count, recent


def _is_ranked_battle(item: dict) -> bool:
    battle = item.get("battle")
    # L'API emploie aussi le type générique "ranked" dans les parties à trophées.
    return isinstance(battle, dict) and battle.get("type") in RANKED_BATTLE_TYPES


def read_ranked_battles(
    path: Path, player_tag: str, *, limit: int | None = RANKED_HISTORY_LIMIT, window=None
) -> list[dict]:
    """Lit les entrées classées de la plus récente à la plus ancienne."""
    return list(_iter_matching_battles(path, normalize_tag(player_tag), _is_ranked_battle, limit=limit, window=window))


def iter_trophy_battles(path: Path, player_tag: str, *, window=None) -> Generator[dict, None, None]:
    """Évite de conserver les objets JSON une fois leurs indicateurs extraits."""
    return _iter_matching_battles(path, normalize_tag(player_tag), is_trophy_battle, limit=None, window=window)


def read_trophy_battles(path: Path, player_tag: str) -> list[dict]:
    return list(iter_trophy_battles(path, player_tag))


def read_trophy_results_by_brawler(
    path: Path, player_tag: str, brawlers: dict[int, str], *, window: tuple[datetime, datetime]
) -> dict[int, BattleResults]:
    """Calcule les résultats des brawlers demandés en parcourant une seule fois les matchs de la période."""
    player_tag = normalize_tag(player_tag)
    with closing(_iter_matching_battles(path, player_tag, is_trophy_battle, limit=None, window=window)) as matches:
        return trophy_results_by_brawler(matches, player_tag, brawlers)


def trophy_results_by_brawler(matches, player_tag: str, brawlers: dict[int, str]) -> dict[int, BattleResults]:
    names_by_id = {key: _brawler_names(key, name) for key, name in brawlers.items()}
    counts = {key: Counter() for key in brawlers}
    for item in matches:
        outcome = battle_outcome(item["battle"], item.get("event"))
        for brawler_id, names in names_by_id.items():
            if _played_brawler(item, player_tag, brawler_id, names):
                counts[brawler_id][outcome] += 1
    return {key: BattleResults.from_counts(totals) for key, totals in counts.items()}
