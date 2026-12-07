"""Catalogue local des skins, relié aux brawlers par ID Supercell."""

import json
from collections.abc import Collection
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from app.brawler_catalog import brawler_catalog, brawler_display_name, brawler_name_key

DATA_PATH = Path(__file__).with_name("data")
SKIN_CATALOG_PATH = DATA_PATH / "skin_catalog.json"
SKIN_IMAGES_PATH = DATA_PATH / "skin_images.zip"
SKINS_PER_PAGE = 24
SKIN_RARITIES = {
    "rare": "Rare",
    "super-rare": "Super rare",
    "epic": "Épique",
    "mythic": "Mythique",
    "legendary": "Légendaire",
    "hypercharge": "Hypercharge",
    "collector": "Collector",
    "unknown": "Rareté inconnue",
}


@dataclass(frozen=True)
class Skin:
    id: int
    name: str
    brawler_id: int
    rarity: str | None
    image_size: tuple[int, int] | None = None

    @property
    def brawler_name(self) -> str:
        return brawler_display_name(self.brawler_id, str(self.brawler_id))

    @property
    def rarity_label(self) -> str:
        return SKIN_RARITIES.get(self.rarity, SKIN_RARITIES["unknown"])


@dataclass(frozen=True)
class SkinPage:
    skins: list[Skin]
    total: int
    page: int
    page_count: int


@lru_cache(maxsize=1)
def skin_catalog() -> tuple[Skin, ...]:
    try:
        rows = json.loads(SKIN_CATALOG_PATH.read_text(encoding="utf-8"))["skins"]
    except (OSError, ValueError, KeyError, TypeError):
        return ()
    skins = (
        Skin(
            id=row["id"],
            name=row["name"],
            brawler_id=row["brawler_id"],
            rarity=row.get("rarity"),
            image_size=tuple(row["image_size"]) if row.get("image_size") else None,
        )
        for row in rows
    )
    return tuple(sorted(skins, key=lambda skin: (brawler_name_key(skin.name), skin.id)))


def skin_brawler_options() -> dict[str, str]:
    names = {key: row["name_fr"] for key, row in brawler_catalog().items()}
    return dict(sorted(names.items(), key=lambda item: brawler_name_key(item[1])))


@lru_cache(maxsize=1)
def skin_catalog_by_id() -> dict[int, Skin]:
    return {skin.id: skin for skin in skin_catalog()}


def search_skins(
    query: str, brawler: str, rarity: str, *, page: int = 1, included_ids: Collection[int] | None = None
) -> SkinPage:
    name_key = brawler_name_key(query)
    matches = [
        skin for skin in skin_catalog()
        if (not name_key or name_key in brawler_name_key(skin.name))
        and (not brawler or brawler == str(skin.brawler_id))
        and (not rarity or rarity == (skin.rarity or "unknown"))
        and (included_ids is None or skin.id in included_ids)
    ]
    page_count = max(1, (len(matches) + SKINS_PER_PAGE - 1) // SKINS_PER_PAGE)
    page = min(max(1, page), page_count)
    start = (page - 1) * SKINS_PER_PAGE
    return SkinPage(matches[start:start + SKINS_PER_PAGE], len(matches), page, page_count)


def read_skin_image(skin_id: int) -> bytes | None:
    try:
        with ZipFile(SKIN_IMAGES_PATH) as archive:
            return archive.read(f"{skin_id}.webp")
    except (OSError, BadZipFile, KeyError):
        return None
