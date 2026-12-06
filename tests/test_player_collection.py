from app.player_collection import CollectionCount, PlayerCollection, summarize_player_collection

SHELLY = 16000000
COLT = 16000001
SPIKE = 16000005
NEW_BRAWLER = 16000999


def test_counts_by_brawler_id_and_deduplicates_each_kind_of_equipment_per_brawler():
    collection = summarize_player_collection({"brawlers": [
        {
            "id": SHELLY, "name": "SHELLY",
            "gadgets": [{"id": 23000255}, {"id": 23000255, "name": "Même gadget"}],
            "starPowers": [{"id": 23000076}, {"id": 23000076}],
            "hyperCharges": [{"id": 23000613}, {"id": 23000613}],
        },
        {"id": SHELLY, "name": "Shelly", "gadgets": [{"id": 23000255}]},
        {
            "id": COLT, "name": "COLT",
            "gadgets": [{"id": 23000255}], "starPowers": [], "hyperCharges": [],
        },
        {"id": NEW_BRAWLER, "name": "Nouveau", "gadgets": [], "starPowers": [], "hyperCharges": []},
    ]})

    assert collection.brawlers == CollectionCount(3)
    assert collection.gadgets == CollectionCount(2)
    assert collection.star_powers == CollectionCount(1)
    assert collection.hypercharges == CollectionCount(1)
    assert dict(collection.by_rarity) == {"Premier brawler": 1, "Rare": 1, "Non renseigné": 1}
    assert dict(collection.by_class) == {"Dégâts bruts": 2, "Non renseigné": 1}
    assert sum(count for _, count in collection.by_rarity) == collection.brawlers.value
    assert sum(count for _, count in collection.by_class) == collection.brawlers.value


def test_empty_lists_return_confirmed_zero_and_missing_roster_returns_unknown_counts():
    empty = summarize_player_collection({"brawlers": []})
    zero = CollectionCount(0)
    assert empty == PlayerCollection(brawlers=zero, gadgets=zero, star_powers=zero, hypercharges=zero)
    assert summarize_player_collection({}) == PlayerCollection()
    assert summarize_player_collection({"brawlers": None}) == PlayerCollection()


def test_missing_or_unidentifiable_equipment_affects_only_its_counter():
    collection = summarize_player_collection({"brawlers": [
        {
            "id": SHELLY,
            "gadgets": [{"id": 23000255}, {"name": "Sans identifiant"}],
            "starPowers": [], "hyperCharges": [], "buffies": {"hyperCharge": True},
        },
        {"id": SPIKE, "starPowers": [{"id": 23000175}], "hyperCharges": []},
    ]})

    assert collection.brawlers == CollectionCount(2)
    assert collection.gadgets == CollectionCount(1, partial=True)
    assert collection.star_powers == CollectionCount(1)
    assert collection.hypercharges == CollectionCount(0)


def test_missing_equipment_is_not_inferred_from_other_brawler_fields():
    collection = summarize_player_collection({"brawlers": [
        {"id": SHELLY, "power": 11, "gadgets": [], "hyperCharges": []},
        {"id": SPIKE, "power": 11, "gadgets": [], "buffies": {"hyperCharge": True}},
    ]})

    assert collection.gadgets == CollectionCount(0)
    assert collection.star_powers == CollectionCount()
    assert collection.hypercharges == CollectionCount(partial=True)


def test_profile_metadata_takes_precedence_per_category_with_a_catalog_fallback():
    collection = summarize_player_collection({"brawlers": [
        {"id": SHELLY, "rarity": {"name": "Legendary"}, "class": {"name": "Unknown"}},
        {"id": COLT, "rarity": "ÉPIQUE", "class": {"name": "Soutien"}},
        {"id": NEW_BRAWLER, "rarity": "Mythic", "class": "Assassin"},
    ]})

    assert dict(collection.by_rarity) == {"Légendaire": 1, "Épique": 1, "Mythique": 1}
    assert dict(collection.by_class) == {"Dégâts bruts": 1, "Soutien": 1, "Assassinat": 1}


def test_a_brawler_without_a_valid_id_leaves_a_lower_bound_and_consistent_breakdowns():
    collection = summarize_player_collection({"brawlers": [
        {"id": SHELLY, "gadgets": [], "starPowers": [], "hyperCharges": [{"id": 23000613}]},
        {"id": True, "gadgets": [{"id": 23000255}]},
    ]})

    assert collection.brawlers == CollectionCount(1, partial=True)
    assert collection.hypercharges == CollectionCount(1, partial=True)
    assert collection.gadgets == CollectionCount(partial=True)
    assert dict(collection.by_rarity) == {"Premier brawler": 1}
    assert dict(collection.by_class) == {"Dégâts bruts": 1}
