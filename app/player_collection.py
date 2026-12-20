"""Compte les brawlers et les capacités possédées d’après le profil du joueur."""

from collections import Counter
from dataclasses import dataclass

from app.brawler_catalog import brawler_catalog
from app.presentation import as_dict, integer_or_none, text_or

UNKNOWN = "Non renseigné"
RARITY_NAMES = {
    "common": "Premier brawler",
    "starting brawler": "Premier brawler",
    "rare": "Rare",
    "super rare": "Super rare",
    "epic": "Épique",
    "mythic": "Mythique",
    "legendary": "Légendaire",
    "ultra legendary": "Ultra légendaire",
}
CLASS_NAMES = {
    "damage dealer": "Dégâts bruts",
    "tank": "Tank",
    "marksman": "Tir d’élite",
    "artillery": "Artillerie",
    "controller": "Contrôle",
    "assassin": "Assassinat",
    "support": "Soutien",
}


@dataclass(frozen=True)
class CollectionCount:
    value: int | None = None
    partial: bool = False


@dataclass(frozen=True)
class PlayerCollection:
    brawlers: CollectionCount = CollectionCount()
    gadgets: CollectionCount = CollectionCount()
    star_powers: CollectionCount = CollectionCount()
    hypercharges: CollectionCount = CollectionCount()
    by_rarity: tuple[tuple[str, int], ...] = ()
    by_class: tuple[tuple[str, int], ...] = ()


def _equipment_count(brawlers: dict[int, list[dict]], field: str, roster_complete: bool) -> CollectionCount:
    total = 0
    complete = roster_complete
    has_observations = False
    for entries in brawlers.values():
        lists = [entry[field] for entry in entries if isinstance(entry.get(field), list)]
        if not lists:
            complete = False
            continue

        has_observations = True
        equipment_ids = set()
        for equipment in lists:
            for item in equipment:
                equipment_id = integer_or_none(as_dict(item).get("id"))
                if equipment_id is None or equipment_id <= 0:
                    complete = False
                else:
                    equipment_ids.add(equipment_id)
        total += len(equipment_ids)

    return CollectionCount(total if complete or total else None, partial=has_observations and not complete)


def _category_name(value: object, names: dict[str, str]) -> str | None:
    if isinstance(value, dict):
        value = value.get("name")
    name = text_or(value, "")
    key = name.casefold().replace("’", "'")
    if key in {"", "unknown", "unclassified", UNKNOWN.casefold(), "—"}:
        return None
    if key in names:
        return names[key]
    return next((label for label in names.values() if label.casefold().replace("’", "'") == key), name)


def _breakdown(brawlers: dict[int, list[dict]], field: str, names: dict[str, str]) -> tuple[tuple[str, int], ...]:
    catalog = brawler_catalog()
    counts = Counter()
    for brawler_id, entries in brawlers.items():
        category = next((name for entry in entries if (name := _category_name(entry.get(field), names))), None)
        if category is None:
            category = _category_name(as_dict(catalog.get(str(brawler_id))).get(field), names)
        counts[category or UNKNOWN] += 1
    return tuple(sorted(counts.items(), key=lambda item: (item[0] == UNKNOWN, item[0].casefold())))


def summarize_player_collection(profile: dict) -> PlayerCollection:
    entries = profile.get("brawlers")
    if not isinstance(entries, list):
        return PlayerCollection()

    brawlers = {}
    roster_complete = True
    for entry in entries:
        brawler = as_dict(entry)
        brawler_id = integer_or_none(brawler.get("id"))
        if brawler_id is None or brawler_id <= 0:
            roster_complete = False
            continue
        brawlers.setdefault(brawler_id, []).append(brawler)

    return PlayerCollection(
        brawlers=CollectionCount(len(brawlers) if roster_complete or brawlers else None, partial=not roster_complete),
        gadgets=_equipment_count(brawlers, "gadgets", roster_complete),
        star_powers=_equipment_count(brawlers, "starPowers", roster_complete),
        hypercharges=_equipment_count(brawlers, "hyperCharges", roster_complete),
        by_rarity=_breakdown(brawlers, "rarity", RARITY_NAMES),
        by_class=_breakdown(brawlers, "class", CLASS_NAMES),
    )

def brawler_rarity(brawler_id: int | None) -> str:
    """Ne proposer que les catégories connues du catalogue local."""
    row = brawler_catalog().get(str(brawler_id), {})
    return RARITY_NAMES.get(text_or(row.get("rarity"), "").casefold(), "")


def brawler_equipment(profile: dict | None) -> dict:
    """Réutilise les règles de comptage de la collection sur chaque fiche."""
    rows = as_dict(profile).get("brawlers")
    equipment = {}
    for entry in rows if isinstance(rows, list) else ():
        key = integer_or_none(as_dict(entry).get("id"))
        if key is None:
            continue
        gear = {}
        for field, label in (("gadgets", "Gadgets"), ("starPowers", "Pouvoirs star"), ("hyperCharges", "Hypercharges")):
            count = _equipment_count({key: [entry]}, field, True)
            if count.value is not None:
                gear[label] = count
        equipment[key] = {"power": integer_or_none(entry.get("power")), "gear": gear}
    return equipment
