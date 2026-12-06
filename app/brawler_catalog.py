"""Métadonnées, noms français et portraits locaux indexés par ID Supercell."""

import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from unicodedata import combining, normalize

APP_PATH = Path(__file__).parent
CATALOG_PATH = APP_PATH / "data" / "brawler_catalog.json"
PORTRAIT_DIRECTORY = Path("brawler-portraits")


@lru_cache(maxsize=1)
def brawler_catalog() -> dict[str, dict]:
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = data.get("brawlers") if isinstance(data, dict) else None
    return rows if isinstance(rows, dict) else {}


def brawler_name_key(name: str) -> str:
    folded = normalize("NFD", name.strip().casefold().replace("’", "'"))
    return "".join(character for character in folded if not combining(character))


def catalog_names(brawler_id: int | None) -> tuple[str, ...]:
    row = brawler_catalog().get(str(brawler_id), {})
    return tuple(name for key in ("name_fr", "name_api") if (name := row.get(key)))


@lru_cache(maxsize=1)
def _french_names_by_alias() -> dict[str, str]:
    names = defaultdict(set)
    for row in brawler_catalog().values():
        french_name = row.get("name_fr")
        if french_name:
            for name in (french_name, row.get("name_api")):
                if name:
                    names[brawler_name_key(name)].add(french_name)
    return {key: next(iter(candidates)) for key, candidates in names.items() if len(candidates) == 1}


def brawler_display_name(brawler_id: int | None, fallback: str) -> str:
    if brawler_id is None:
        return _french_names_by_alias().get(brawler_name_key(fallback), fallback)
    return brawler_catalog().get(str(brawler_id), {}).get("name_fr") or fallback


def brawler_portrait_path(brawler_id: int | None) -> str | None:
    if not brawler_catalog().get(str(brawler_id), {}).get("portrait_source"):
        return None
    path = PORTRAIT_DIRECTORY / f"{brawler_id}.webp"
    return path.as_posix() if (APP_PATH / "static" / path).is_file() else None
