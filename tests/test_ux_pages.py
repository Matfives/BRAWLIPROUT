"""Contrats de présentation des pages métier, sans collecte additionnelle."""
from app import main
from app.player_collection import brawler_equipment
from test_account_pages import _enter, _set_primary


def test_equipment_distinguishes_unknown_empty_partial_and_duplicate():
    gear = brawler_equipment({"brawlers": [
        {"id": 10, "power": 8, "starPowers": [], "gadgets": [{"id": 7}, {"id": 7}, {}]},
        {"id": 20}, None,
    ]})
    assert gear[10]["power"] == 8
    assert gear[10]["gear"]["Gadgets"].value == 1
    assert gear[10]["gear"]["Gadgets"].partial
    assert gear[10]["gear"]["Pouvoirs star"].value == 0
    assert "Hypercharges" not in gear[10]["gear"]
    assert gear[20] == {"power": None, "gear": {}}


def test_pages_reuse_same_player_and_restore_original(client_factory, profile, monkeypatch):
    profile.update(rankedRankName="Masters I", rankedElo=9312)
    profile["brawlers"][0].update(power=11, gadgets=[{"id": 10}])
    client, calls = client_factory()
    root = "/joueurs/" + profile["tag"][1:]
    _enter(client, "Orion")
    _set_primary(client, root)
    before = len(calls)
    page = client.get(root)
    assert "MON PROFIL · SUIVI ACTIF" in page.text and "Maîtres I" in page.text
    assert "Collection du joueur" in page.text and "insights.js" in page.text
    assert "Niveau 11" in client.get(root + "/brawlers").text
    assert "db-ring" in client.get("/ranked").text
    trophies = client.get("/trophees")
    assert "Record des relevés affichés" in trophies.text and "Explorer les relevés" in trophies.text
    assert len(calls) == before
    monkeypatch.setitem(main.templates.env.globals, "ux_v2", False)
    for url in (root, "/ranked", "/trophees", "/brawlers", "/recaps", "/parametres"):
        old = client.get(url)
        assert old.status_code == 200
        assert "pages.css" not in old.text and "insights.js" not in old.text
        assert "db-ring" not in old.text and "gear-list" not in old.text
    assert len(calls) == before
