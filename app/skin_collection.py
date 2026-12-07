"""Déclarations et skins équipés observés dans le profil, par tag joueur."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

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


@dataclass(frozen=True)
class SkinStatus:
    declared: bool
    seen_on_profile: bool


def read_skin_collection(path: Path, player_tag: str) -> dict[int, SkinStatus]:
    if not path.is_file():
        return {}
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        try:
            rows = connection.execute(
                "SELECT skin_id, declared, seen_on_profile FROM player_skins WHERE player_tag = ?",
                (normalize_tag(player_tag),),
            )
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: player_skins":
                return {}
            raise
        return {skin_id: SkinStatus(bool(declared), bool(seen)) for skin_id, declared, seen in rows}


def set_manual_skin(path: Path, player_tag: str, skin_id: int, *, owned: bool) -> None:
    key = (normalize_tag(player_tag), skin_id)
    if not owned and not path.is_file():
        return
    with closing(sqlite3.connect(path)) as connection, connection:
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
