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

def test_gallery_local_data_escaping_and_lazy_loading(client_factory, profile, monkeypatch):
    profile["brawlers"] = [dict(id=16000000 + i, name='"><img src=x onerror=alert(1)>', trophies=i,
                                gadgets=[], starPowers=[], hyperCharges=[]) for i in range(6)]
    client, calls = client_factory()
    _enter(client, "Orion")
    _set_primary(client, "/joueurs/" + profile["tag"][1:])
    before = len(calls)
    html = client.get("/brawlers").text
    assert 'data-rarity="Rare"' in html and 'data-density="compact"' in html
    assert '<img src=x' not in html and '&lt;img' in html
    assert html.count('decoding="async" loading="lazy"') >= 2
    assert "Pouvoirs star" in html and 'href="#i-hyper"' in html
    monkeypatch.setitem(main.templates.env.globals, "ux_v2", False)
    assert 'roster.js' not in client.get("/brawlers").text
    monkeypatch.setitem(main.templates.env.globals, "ux_v2", True)
    assert 'roster.js' in client.get("/brawlers").text
    assert len(calls) == before


def test_compose_forwards_switch():
    from pathlib import Path

    compose = (Path(__file__).parents[1] / "compose.yaml").read_text(encoding="utf-8")
    assert 'BRAWL_UX_V2: "${BRAWL_UX_V2:-1}"' in compose

def test_chart_constant_negative_and_long_history():
    from datetime import datetime, timedelta, timezone

    from app.trophy_chart import present_trophy_chart
    from app.trophy_history import TrophyPoint

    start = datetime(2026, 3, 28, 12, tzinfo=timezone.utc)
    assert present_trophy_chart(()) is None
    samples = tuple(TrophyPoint(start + timedelta(minutes=i), value)
                    for i, value in enumerate([500, 500, 400, None, 600] + [501] * 4995))
    assert not present_trophy_chart(samples[:1])["segments"]
    flat = present_trophy_chart(samples[:2])
    assert flat["points"][0]["y"] == flat["points"][1]["y"]
    chart = present_trophy_chart(samples)
    assert len(chart["segments"]) == 2 and len(chart["points"]) == 4999
    assert chart["points"][2]["y"] > chart["points"][0]["y"] > chart["points"][3]["y"]
    assert chart["points"][-1]["point"] == samples[-1]

def test_daily_samples_at_paris_winter_time_change():
    from datetime import datetime, timedelta, timezone

    from app.dashboard import chart_series
    from app.trophy_history import TrophyPoint

    start = datetime(2026, 10, 23, 22, 30, tzinfo=timezone.utc)
    points = tuple(TrophyPoint(start + timedelta(days=i), 100+i) for i in range(4))
    chart = chart_series(points, start)
    assert [(p[1], p[2]) for p in chart["points"]] == [
        (100, "24/10/2026 00:30"), (102, "25/10/2026 23:30"), (103, "26/10/2026 23:30"),
    ]
    assert chart["delta"] == 3
