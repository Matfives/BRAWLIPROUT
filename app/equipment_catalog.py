"""Totaux des équipements disponibles d’après un instantané local."""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.presentation import as_dict, integer_or_none

EQUIPMENT_CATALOG_PATH = Path(__file__).with_name("data") / "equipment_catalog.json"


@dataclass(frozen=True)
class EquipmentTotals:
    gadgets: int | None = None
    star_powers: int | None = None
    hypercharges: int | None = None


def _equipment_total(brawlers: dict, coverage: dict, category: str) -> int | None:
    verified = as_dict(coverage.get(category))
    if verified.get("complete") is not True or integer_or_none(verified.get("covered_brawler_count")) != len(brawlers):
        return None

    ids = set()
    for brawler in brawlers.values():
        equipment = as_dict(brawler).get(category)
        if not isinstance(equipment, list):
            return None
        for item in equipment:
            equipment_id = integer_or_none(item)
            if equipment_id is None or equipment_id <= 0:
                return None
            ids.add(equipment_id)
    return len(ids)


def summarize_equipment_catalog(data: object) -> EquipmentTotals:
    catalog = as_dict(data)
    brawlers = as_dict(catalog.get("brawlers"))
    if not brawlers or integer_or_none(catalog.get("brawler_count")) != len(brawlers):
        return EquipmentTotals()
    coverage = as_dict(catalog.get("coverage"))
    return EquipmentTotals(
        gadgets=_equipment_total(brawlers, coverage, "gadgets"),
        star_powers=_equipment_total(brawlers, coverage, "star_powers"),
        hypercharges=_equipment_total(brawlers, coverage, "hypercharges"),
    )


@lru_cache(maxsize=1)
def read_equipment_totals() -> EquipmentTotals:
    try:
        contents = json.loads(EQUIPMENT_CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return EquipmentTotals()
    return summarize_equipment_catalog(contents)
