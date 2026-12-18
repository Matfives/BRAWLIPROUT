import json
import sqlite3
from collections import Counter
from contextlib import closing

import httpx
import pytest

from app import config
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from app.skin_collection import SkinStatus, read_skin_collection, set_manual_skin
from conftest import TEST_TOKEN

MATHIS, JADE, SACHA = "#MATHIS", "#8JADE", "#9SACHA"
COLT, ROCKSTAR_COLT = 16000001, 29000002
PLAYERS = {MATHIS: ("Mathis", 586, 34000), JADE: ("Jade", 670, 23000), SACHA: ("Sacha", 875, 28000)}


def _reply(request):
    tag = request.url.path.split("/")[3]
    name, trophies, total = PLAYERS[tag]
    if request.url.path.endswith("/battlelog"):
        return httpx.Response(200, json={"items": [{
            "battleTime": "20261205T143300.000Z",
            "event": {"mode": "brawlBall", "map": f"Arène de {name}"},
            "battle": {"type": "ranked", "trophyChange": 8, "teams": [[{"tag": tag, "brawler": {"id": COLT}}]]},
        }]})
    return httpx.Response(200, json={"tag": tag, "name": name, "trophies": total, "brawlers": [
        {"id": COLT, "name": "COLT", "trophies": trophies, "prestigeLevel": 0},
    ]})


@pytest.mark.parametrize("configured", [True, False])
def test_home_displays_search_without_collecting_or_showing_the_default_profile(client_factory, archive_path, monkeypatch, configured):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    if configured:
        config.ENV_FILE.write_text('BRAWL_PLAYER_TAG="#MATHIS"\n', encoding="utf-8")
    client, requests = client_factory(lambda request: httpx.Response(503))

    for path in ("/", "/?refresh=1"):
        page = client.get(path)
        assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
        assert '<h1 id="page-title">Rechercher <span>un joueur</span></h1>' in page.text
        assert 'method="get" action="/joueurs"' in page.text
        assert '<label for="player-search-tag">Tag Brawl Stars</label>' in page.text and ">Rechercher</button>" in page.text
        steps = [
            "Rechercher</button>", "Recherche ton tag Brawl Stars", "Crée ton compte gratuit ou connecte-toi",
            "Active le suivi automatique", "Retrouve ta progression et tes statistiques",
        ]
        positions = [page.text.index(label) for label in steps]
        assert positions == sorted(positions)
        assert 'href="/connexion">Se connecter</a>' in page.text
        assert "/tableau-de-bord" not in page.text
        for personal_text in ("Mathis", MATHIS, "MON PROFIL", "Actualiser", "Ma collection", TEST_TOKEN):
            assert personal_text not in page.text
    assert requests == [] and not archive_path.exists()


def test_searching_two_players_from_home_keeps_their_history_and_default_separate(client_factory, archive_path, monkeypatch):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    config.ENV_FILE.write_text('BRAWL_PLAYER_TAG="#MATHIS"\n', encoding="utf-8")
    client, requests = client_factory(_reply)
    dashboard = client.get("/local/tableau-de-bord")
    assert "Mathis" in dashboard.text and 'action="/local/tableau-de-bord"' in dashboard.text

    for submitted, tag in (("  #8jade  ", JADE), ("9sacha", SACHA)):
        assert "Mathis" not in client.get("/").text
        profile = client.get("/joueurs", params={"tag": submitted})
        name, trophies, total = PLAYERS[tag]
        assert profile.url.path == f"/joueurs/{tag[1:]}"
        assert f"<h1>{name}</h1>" in profile.text and f"Arène de {name}" in profile.text
        assert f"{total:,}".replace(",", "\u202f") in profile.text
        assert 'href="/">Rechercher un joueur</a>' in profile.text
        detail = client.get(f"/joueurs/{tag[1:]}/brawlers/{COLT}")
        assert detail.status_code == 200 and f"<dd>{trophies}</dd>" in detail.text
        assert 'href="/">Rechercher un joueur</a>' in detail.text

    assert config.load_player_tag() == MATHIS and "Mathis" in client.get("/local/tableau-de-bord").text
    assert Counter(request.url.path.split("/")[3] for request in requests) == {MATHIS: 2, JADE: 2, SACHA: 2}
    with closing(sqlite3.connect(archive_path)) as connection:
        assert dict(connection.execute("SELECT player_tag, trophies FROM account_trophy_points")) == {
            tag: data[2] for tag, data in PLAYERS.items()
        }
        assert dict(connection.execute("SELECT player_tag, trophies FROM brawler_trophy_points")) == {
            tag: data[1] for tag, data in PLAYERS.items()
        }
        assert {tag: json.loads(payload)["event"]["map"] for tag, payload in connection.execute(
            "SELECT player_tag, payload FROM battles"
        )} == {tag: f"Arène de {data[0]}" for tag, data in PLAYERS.items()}


def test_public_mode_closes_local_pages_and_mutations_but_keeps_the_catalogue(client_factory, archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_PLAYER_TAG", MATHIS)
    config.ENV_FILE.write_text("BRAWL_LOCAL_DASHBOARD_ENABLED=0\n", encoding="utf-8")
    save_prestige_goal(archive_path, MATHIS, COLT, "COLT", 1)
    set_manual_skin(archive_path, MATHIS, ROCKSTAR_COLT, owned=True)
    client, requests = client_factory(_reply)

    home = client.get("/")
    assert home.status_code == 200 and 'action="/joueurs"' in home.text
    assert 'href="/tableau-de-bord"' not in home.text
    for path in (
        "/tableau-de-bord", "/tableau-de-bord?refresh=1", "/brawlers", f"/brawlers/{COLT}",
        "/trophees", "/objectifs", "/ranked", "/cartes", "/modes", "/modes/showdown", "/modes/showdown/carte",
    ):
        assert client.get("/local" + path).status_code == 404
    assert client.post(f"/local/objectifs/{COLT}", data={"action": "remove"}).status_code == 404
    assert client.post(f"/local/skins/{ROCKSTAR_COLT}/collection", data={"action": "remove"}).status_code == 404
    dashboard = client.get("/tableau-de-bord", follow_redirects=False)
    assert dashboard.status_code == 303 and dashboard.headers["location"] == "/connexion?retour=profil"
    catalogue = client.get("/skins?q=rockeur&collection=1")
    assert catalogue.status_code == 200 and "COLT LE ROCKEUR" in catalogue.text
    for private_text in ("Déclaré manuellement", "Je possède ce skin", 'name="collection"', "/tableau-de-bord"):
        assert private_text not in catalogue.text
    assert requests == []
    assert read_prestige_goals(archive_path, MATHIS)[0].target_prestige == 1
    assert read_skin_collection(archive_path, MATHIS) == {ROCKSTAR_COLT: SkinStatus(True, False)}

    direct = client.get(f"/joueurs/{JADE[1:]}/brawlers/{COLT}")
    assert direct.status_code == 200 and "<dd>670</dd>" in direct.text
    assert len(requests) == 2
