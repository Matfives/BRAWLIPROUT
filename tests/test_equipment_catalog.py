import json

from app.equipment_catalog import (
    EQUIPMENT_CATALOG_PATH,
    EquipmentTotals,
    read_equipment_totals,
    summarize_equipment_catalog,
)
from app.player_collection import CollectionCount, summarize_player_collection

SHELLY = "16000000"
COLT = "16000001"


def _catalog(brawlers):
    return {
        "brawler_count": len(brawlers),
        "brawlers": brawlers,
        "coverage": {
            category: {"complete": True, "covered_brawler_count": len(brawlers)}
            for category in ("gadgets", "star_powers", "hypercharges")
        },
    }


def test_locked_brawler_equipment_adds_to_the_maximum_only_and_duplicate_ids_count_once():
    shelly = {"gadgets": [23000255, 23000255], "star_powers": [23000076], "hypercharges": []}
    colt = {"gadgets": [23000255, 23000256], "star_powers": [23000077], "hypercharges": [23000614]}
    owned = summarize_player_collection({"brawlers": [
        {"id": int(SHELLY), "gadgets": [{"id": 23000255}, {"id": 23000255}], "starPowers": [], "hyperCharges": []},
    ]})

    assert summarize_equipment_catalog(_catalog({SHELLY: shelly})) == EquipmentTotals(1, 1, 0)
    assert summarize_equipment_catalog(_catalog({SHELLY: shelly, COLT: colt})) == EquipmentTotals(2, 2, 1)
    assert (owned.gadgets, owned.star_powers, owned.hypercharges) == (
        CollectionCount(1), CollectionCount(0), CollectionCount(0),
    )


def test_incomplete_or_unverified_categories_have_an_independent_unknown_maximum():
    data = _catalog({
        SHELLY: {"gadgets": [23000255], "star_powers": [23000076]},
        COLT: {"gadgets": [], "star_powers": [23000077], "hypercharges": [23000614]},
    })
    data["coverage"]["star_powers"]["complete"] = False
    assert summarize_equipment_catalog(data) == EquipmentTotals(1, None, None)

    data["brawlers"][SHELLY]["hypercharges"] = []
    assert summarize_equipment_catalog(data) == EquipmentTotals(1, None, 1)


def test_snapshot_covers_the_verified_roster_for_all_three_categories():
    data = json.loads(EQUIPMENT_CATALOG_PATH.read_text(encoding="utf-8"))
    assert data["brawler_count"] == len(data["brawlers"]) == 109
    assert "16000111" in data["brawlers"]  # Les Grenouilles du tonnerre.
    assert set(data["excluded_brawlers"]) == {"16000088", "16000112", "16000113"}
    assert read_equipment_totals() == EquipmentTotals(218, 218, 109)
    for category, source in data["coverage"].items():
        assert source["source_brawler_count"] == 112 and source["covered_brawler_count"] == 109
        assert source["distinct_equipment_count"] == getattr(read_equipment_totals(), category)
