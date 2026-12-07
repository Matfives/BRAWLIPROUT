import json
from io import BytesIO
from zipfile import ZipFile

from PIL import Image

from app.brawler_catalog import brawler_catalog
from app.skin_catalog import (
    SKIN_CATALOG_PATH,
    SKIN_IMAGES_PATH,
    SKIN_RARITIES,
    SKINS_PER_PAGE,
    read_skin_image,
    search_skins,
    skin_brawler_options,
    skin_catalog,
)


def test_snapshot_uses_unique_supercell_ids_and_measures_its_coverage():
    metadata = json.loads(SKIN_CATALOG_PATH.read_text(encoding="utf-8"))
    skins = skin_catalog()
    brawlers = brawler_catalog()
    covered = {skin.brawler_id for skin in skins}
    assert len({skin.id for skin in skins}) == len(skins)
    assert all(29_000_000 <= skin.id < 30_000_000 and skin.name for skin in skins)
    assert all(str(skin.brawler_id) in brawlers for skin in skins)
    assert all(skin.rarity in SKIN_RARITIES or skin.rarity is None for skin in skins)
    assert metadata["coverage"] == {
        "brawlers_in_project": len(brawlers),
        "brawlers_with_skins": len(covered),
        "skins": len(skins),
        "illustrated_skins": sum(skin.image_size is not None for skin in skins),
        "unknown_rarity": sum(skin.rarity is None for skin in skins),
    }
    assert metadata["brawlers_without_skins"] == sorted({int(key) for key in brawlers} - covered)
    assert 29000000 not in {skin.id for skin in skins}  # Apparence par défaut de Shelly.
    assert skin_brawler_options()["16000004"] == "Ricochet"


def test_search_combines_a_case_and_accent_insensitive_name_with_id_and_rarity():
    result = search_skins("  rockEUR ", "16000001", "rare")
    skin, = result.skins
    assert result.total == 1
    assert (skin.id, skin.name, skin.brawler_id, skin.brawler_name) == (29000002, "COLT LE ROCKEUR", 16000001, "Colt")
    assert search_skins("rockeur", "16000000", "rare").total == 0
    assert search_skins("rockeur", "16000001", "epic").total == 0

    shelly = search_skins("sorciere", "16000000", "epic")
    assert shelly.total == 1 and shelly.skins[0].name == "SHELLY SORCIÈRE"


def test_unknown_rarity_and_no_results_are_distinct():
    result = search_skins("star", "16000000", "unknown")
    skin, = result.skins
    assert skin.id == 29000052 and skin.rarity is None
    assert skin.rarity_label == "Rareté inconnue"
    empty = search_skins("introuvable999", "", "")
    assert empty.total == 0 and not empty.skins


def test_paging_keeps_the_total_and_stable_order():
    first = search_skins("", "", "")
    second = search_skins("", "", "", page=2)
    assert first.total == second.total == len(skin_catalog())
    assert first.page_count == second.page_count > 1
    assert len(first.skins) == len(second.skins) == SKINS_PER_PAGE
    assert {skin.id for skin in first.skins}.isdisjoint(skin.id for skin in second.skins)
    assert search_skins("", "", "", page=999).page == first.page_count


def test_each_referenced_image_is_a_valid_webp_with_the_reported_dimensions():
    illustrated = {f"{skin.id}.webp": skin.image_size for skin in skin_catalog() if skin.image_size}
    with ZipFile(SKIN_IMAGES_PATH) as archive:
        assert set(archive.namelist()) == illustrated.keys() | {"LICENSE-BSInfo-CDN.txt"}
        assert archive.testzip() is None
        for filename, size in illustrated.items():
            with Image.open(BytesIO(archive.read(filename))) as image:
                image.load()
                assert image.format == "WEBP" and image.size == size
                assert max(image.size) <= 320
    assert read_skin_image(29000002).startswith(b"RIFF")
    assert read_skin_image(29999999) is None
