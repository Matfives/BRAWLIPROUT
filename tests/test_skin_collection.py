import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from app.battle_archive import read_archive, save_battles
from app.skin_collection import SkinStatus, read_skin_collection, save_profile_skins, set_manual_skin

PLAYER = "#2ABC123"
OTHER_PLAYER = "#8RIVAL"
COLT = 16000001
SHELLY = 16000000
ROCKSTAR_COLT = 29000002
STAR_SHELLY = 29000052


def _colt_profile(tag=PLAYER):
    return {"tag": tag, "brawlers": [{"id": COLT, "skin": {"id": ROCKSTAR_COLT, "name": "COLT LE ROCKEUR"}}]}


def test_manual_selection_persists_by_normalized_tag_and_can_be_removed(archive_path):
    assert read_skin_collection(archive_path, PLAYER) == {}
    assert not archive_path.exists()
    set_manual_skin(archive_path, " 2abc123 ", ROCKSTAR_COLT, owned=True)
    set_manual_skin(archive_path, PLAYER, ROCKSTAR_COLT, owned=True)
    assert read_skin_collection(archive_path, PLAYER) == {ROCKSTAR_COLT: SkinStatus(True, False)}
    assert read_skin_collection(archive_path, OTHER_PLAYER) == {}

    set_manual_skin(archive_path, OTHER_PLAYER, ROCKSTAR_COLT, owned=True)
    set_manual_skin(archive_path, PLAYER, ROCKSTAR_COLT, owned=False)
    set_manual_skin(archive_path, PLAYER, ROCKSTAR_COLT, owned=False)
    assert read_skin_collection(archive_path, PLAYER) == {}
    assert read_skin_collection(archive_path, OTHER_PLAYER) == {ROCKSTAR_COLT: SkinStatus(True, False)}


def test_observation_uses_skin_id_brawler_id_and_the_profile_tag(archive_path):
    profile = _colt_profile(OTHER_PLAYER)
    save_profile_skins(archive_path, PLAYER, profile)
    assert not archive_path.exists()

    profile = _colt_profile(" 2abc123 ")
    profile["brawlers"].extend([
        {"id": COLT, "skin": {"id": STAR_SHELLY}},  # Skin appartenant à un autre brawler.
        {"id": SHELLY, "skin": {"id": 29000000}},  # Apparence par défaut, hors catalogue.
        {"id": SHELLY, "skin": {"id": "29000052"}},
        {"id": SHELLY, "skins": [{"id": STAR_SHELLY}]},
    ])
    save_profile_skins(archive_path, PLAYER, profile)
    save_profile_skins(archive_path, PLAYER, profile)
    assert read_skin_collection(archive_path, PLAYER) == {ROCKSTAR_COLT: SkinStatus(False, True)}
    assert read_skin_collection(archive_path, OTHER_PLAYER) == {}


def test_concurrent_updates_keep_one_row_and_preserve_both_sources(archive_path):
    with ThreadPoolExecutor(max_workers=4) as workers:
        jobs = [
            workers.submit(save_profile_skins, archive_path, PLAYER, _colt_profile()),
            workers.submit(set_manual_skin, archive_path, PLAYER, ROCKSTAR_COLT, owned=True),
            workers.submit(save_profile_skins, archive_path, PLAYER, _colt_profile()),
            workers.submit(set_manual_skin, archive_path, PLAYER, ROCKSTAR_COLT, owned=True),
        ]
        for job in jobs:
            job.result()
    with closing(sqlite3.connect(archive_path)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM player_skins").fetchone() == (1,)
    assert read_skin_collection(archive_path, PLAYER) == {ROCKSTAR_COLT: SkinStatus(True, True)}

    set_manual_skin(archive_path, PLAYER, ROCKSTAR_COLT, owned=False)
    save_profile_skins(archive_path, PLAYER, {"tag": PLAYER, "brawlers": [{"id": COLT}]})
    assert read_skin_collection(archive_path, PLAYER) == {ROCKSTAR_COLT: SkinStatus(False, True)}


def test_previous_battles_are_kept_when_the_skin_table_is_added(archive_path):
    battle = {"battleTime": "20261201T120000.000Z", "battle": {"type": "ranked"}}
    save_battles(archive_path, PLAYER, [battle])
    assert read_skin_collection(archive_path, PLAYER) == {}
    set_manual_skin(archive_path, PLAYER, ROCKSTAR_COLT, owned=True)
    assert read_archive(archive_path, PLAYER) == (1, [battle])


def test_collector_records_profiles_without_an_extra_request(client_factory, archive_path, profile):
    profile["brawlers"][0]["skin"] = {"id": STAR_SHELLY, "name": "SHELLY STAR"}
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200
    assert read_skin_collection(archive_path, PLAYER) == {STAR_SHELLY: SkinStatus(False, True)}
    assert len(requests) == 4  # Deux appels par collecte.
