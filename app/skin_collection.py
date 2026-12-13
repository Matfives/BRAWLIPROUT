"""Déclarations de skins par compte et observations partagées par tag."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from app.accounts import _begin_account_scope_write
from app.config import ConfigurationError, normalize_tag
from app.presentation import as_dict, integer_or_none
from app.skin_catalog import skin_catalog_by_id

CREATE_PLAYER_SKINS = """
    CREATE TABLE IF NOT EXISTS player_skins (
        player_tag TEXT NOT NULL,
        skin_id INTEGER NOT NULL CHECK (skin_id > 0),
        declared INTEGER NOT NULL DEFAULT 0 CHECK (declared IN (0, 1)),
        seen_on_profile INTEGER NOT NULL DEFAULT 0 CHECK (seen_on_profile IN (0, 1)),
        PRIMARY KEY (player_tag, skin_id)
    )
"""
CREATE_ACCOUNT_SKINS = """
    CREATE TABLE IF NOT EXISTS account_skin_declarations (
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        player_tag TEXT NOT NULL,
        skin_id INTEGER NOT NULL CHECK (skin_id > 0),
        PRIMARY KEY (account_id, player_tag, skin_id)
    )
"""


@dataclass(frozen=True)
class SkinStatus:
    declared: bool
    seen_on_profile: bool


def read_skin_collection(path: Path, player_tag: str, *, account_id: int | None = None) -> dict[int, SkinStatus]:
    if not path.is_file():
        return {}
    uri = path.resolve().as_uri() + "?mode=ro"
    tag = normalize_tag(player_tag)
    with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
        connection.execute("BEGIN")
        statuses = {}
        try:
            columns = "skin_id, declared, seen_on_profile" if account_id is None else "skin_id, 0, seen_on_profile"
            criteria = "player_tag = ?" if account_id is None else "player_tag = ? AND seen_on_profile = 1"
            rows = connection.execute(
                f"SELECT {columns} FROM player_skins WHERE {criteria}", (tag,),
            )
            statuses = {skin_id: SkinStatus(bool(declared), bool(seen)) for skin_id, declared, seen in rows}
        except sqlite3.OperationalError as error:
            if str(error) != "no such table: player_skins":
                raise
        if account_id is not None:
            try:
                declared = connection.execute(
                    "SELECT skin_id FROM account_skin_declarations WHERE account_id = ? AND player_tag = ?",
                    (account_id, tag),
                )
                for (skin_id,) in declared:
                    statuses[skin_id] = SkinStatus(True, skin_id in statuses)
            except sqlite3.OperationalError as error:
                if str(error) != "no such table: account_skin_declarations":
                    raise
        return statuses


def set_manual_skin(
    path: Path, player_tag: str, skin_id: int, *, owned: bool, account_id: int | None = None,
    session_token: str | None = None,
) -> None:
    key = (normalize_tag(player_tag), skin_id)
    if not owned and not path.is_file():
        return
    with closing(sqlite3.connect(path)) as connection, connection:
        if account_id is not None:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(CREATE_ACCOUNT_SKINS)
            if session_token is not None:
                _begin_account_scope_write(connection, session_token, account_id, key[0])
            if owned:
                connection.execute(
                    "INSERT INTO account_skin_declarations VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                    (account_id, *key),
                )
            else:
                connection.execute(
                    "DELETE FROM account_skin_declarations WHERE account_id = ? AND player_tag = ? AND skin_id = ?",
                    (account_id, *key),
                )
            return
        connection.execute(CREATE_PLAYER_SKINS)
        if owned:
            connection.execute(
                """
                INSERT INTO player_skins (player_tag, skin_id, declared) VALUES (?, ?, 1)
                ON CONFLICT (player_tag, skin_id) DO UPDATE SET declared = 1
                """,
                key,
            )
        else:
            connection.execute(
                "UPDATE player_skins SET declared = 0 WHERE player_tag = ? AND skin_id = ?",
                key,
            )
            connection.execute(
                "DELETE FROM player_skins WHERE player_tag = ? AND skin_id = ? AND seen_on_profile = 0",
                key,
            )


def _observed_skin_ids(profile: dict, player_tag: str) -> set[int]:
    tag = profile.get("tag")
    brawlers = profile.get("brawlers")
    if not isinstance(tag, str) or not isinstance(brawlers, list):
        return set()
    try:
        if normalize_tag(tag) != player_tag:
            return set()
    except ConfigurationError:
        return set()

    catalog = skin_catalog_by_id()
    observed = set()
    for entry in brawlers:
        brawler = as_dict(entry)
        brawler_id = integer_or_none(brawler.get("id"))
        skin_id = integer_or_none(as_dict(brawler.get("skin")).get("id"))
        if skin_id in catalog and catalog[skin_id].brawler_id == brawler_id:
            observed.add(skin_id)
    return observed


def save_profile_skins(path: Path, player_tag: str, profile: dict) -> None:
    """Conserve les observations d’équipement même si le profil change plus tard."""
    player_tag = normalize_tag(player_tag)
    observed = _observed_skin_ids(profile, player_tag)
    if not observed:
        return
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(CREATE_PLAYER_SKINS)
        connection.executemany(
            """
            INSERT INTO player_skins (player_tag, skin_id, seen_on_profile) VALUES (?, ?, 1)
            ON CONFLICT (player_tag, skin_id) DO UPDATE SET seen_on_profile = 1
            """,
            ((player_tag, skin_id) for skin_id in observed),
        )
