"""Archive locale des objets du journal, séparée par tag de joueur."""

import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from app.battle_participants import player_brawler_groups
from app.battle_time import parse_battle_time
from app.config import ROOT_DIR, normalize_tag

ARCHIVE_DB = ROOT_DIR / "battles.sqlite3"

CREATE_BATTLES = """
    CREATE TABLE IF NOT EXISTS battles (
        player_tag TEXT NOT NULL,
        battle_key TEXT NOT NULL,
        battle_time TEXT,
        payload TEXT NOT NULL,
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


def save_battles(path: Path, player_tag: str, items: list) -> int:
    """Enregistre tout le lot dans une transaction et renvoie le total du joueur."""
    player_tag = normalize_tag(player_tag)
    records = [_record(player_tag, item) for item in items if isinstance(item, dict)]
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(CREATE_BATTLES)
        connection.executemany(
            """
            INSERT INTO battles (player_tag, battle_key, battle_time, payload)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (player_tag, battle_key) DO NOTHING
            """,
            records,
        )
        return _count(connection, player_tag)


def read_archive(path: Path, player_tag: str) -> tuple[int, list[dict]]:
    """Lit le total et les cinq dernières parties sans contacter l'API."""
    player_tag = normalize_tag(player_tag)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(CREATE_BATTLES)
        connection.execute("BEGIN")  # Le total et les parties proviennent du même état de la base.
        count = _count(connection, player_tag)
        rows = connection.execute(
            """
            SELECT payload FROM battles WHERE player_tag = ?
            ORDER BY battle_time DESC, rowid DESC
            LIMIT 5
            """,
            (player_tag,),
        ).fetchall()
    return count, [json.loads(payload) for (payload,) in rows]


def _played_brawler(item: dict, player_tag: str, brawler_id: int, brawler_name: str) -> bool:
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
            if entry_id is None and brawler_name and isinstance(entry_name, str):
                if entry_name.strip().casefold() == brawler_name:
                    return True
    return False


def read_brawler_battles(
    path: Path, player_tag: str, brawler_id: int, brawler_name: str = ""
) -> list[dict]:
    """Lit jusqu'à dix matchs du joueur avec ce brawler, du plus récent au plus ancien."""
    if not path.is_file():
        return []
    player_tag = normalize_tag(player_tag)
    name = brawler_name.strip().casefold()
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        try:
            rows = connection.execute(
                """
                SELECT payload FROM battles WHERE player_tag = ?
                ORDER BY battle_time DESC, rowid DESC
                """,
                (player_tag,),
            )
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: battles":
                return []
            raise

        # La limite s'applique aux matchs correspondants, pas aux premières lignes.
        matches = []
        for (payload,) in rows:
            item = json.loads(payload)
            if _played_brawler(item, player_tag, brawler_id, name):
                matches.append(item)
                if len(matches) == 10:
                    break
        return matches
