"""Aperçus des cartes du catalogue local, associés aux IDs du journal."""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zipfile import BadZipFile, ZipFile

DATA_PATH = Path(__file__).with_name("data")
MAP_PREVIEW_INDEX = DATA_PATH / "map_previews.json"
MAP_PREVIEW_ARCHIVE = DATA_PATH / "map_previews.zip"


@dataclass(frozen=True)
class MapPreview:
    image: int
    width: int
    height: int


@lru_cache(maxsize=1)
def _preview_index() -> dict[str, dict]:
    try:
        return json.loads(MAP_PREVIEW_INDEX.read_text(encoding="utf-8"))["maps"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def find_map_preview(name: str, map_ids: tuple[int, ...]) -> MapPreview | None:
    if not name or not MAP_PREVIEW_ARCHIVE.is_file():
        return None
    index = _preview_index()
    for map_id in map_ids:
        if (row := index.get(str(map_id))) is not None:
            return MapPreview(row["image"], row["width"], row["height"])
    if map_ids:
        return None

    # Un ancien journal sans ID utilise le nom seulement s’il désigne une seule image du catalogue.
    key = name.strip().casefold()
    matches = {MapPreview(row["image"], row["width"], row["height"])
               for row in index.values() if row["name"].strip().casefold() == key}
    return matches.pop() if len(matches) == 1 else None


def read_map_preview(image_id: int) -> bytes | None:
    try:
        with ZipFile(MAP_PREVIEW_ARCHIVE) as archive:
            return archive.read(f"{image_id}.webp")
    except (OSError, BadZipFile, KeyError):
        return None
