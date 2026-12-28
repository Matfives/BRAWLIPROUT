import logging

import httpx
import pytest

from app import config
from app.config import ConfigurationError, Settings, normalize_tag
from app.presentation import parse_battle_time, present_battles
from conftest import TEST_TOKEN


def test_real_page_with_mock_api(client_factory, caplog):
    client, requests = client_factory()
    with caplog.at_level(logging.DEBUG):
        response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert '<html lang="fr">' in response.text
    assert "ProutMan" in response.text
    assert "#2ABC123" in response.text
    assert "42\u202f137" in response.text
    assert response.text.count('<li class="battle-row">') == 5
    positions = [response.text.index(name) for name in ("Spike", "Colt", "Brock", "Polly", "Billie")]
    assert positions == sorted(positions)
    assert "OLD BRAWLER" not in response.text
    assert "MORTIS" not in response.text
    assert "05/12/2026" in response.text
    assert "15:52" in response.text  # UTC + 1 en décembre.
    for label in ("Brawl Ball", "Backyard Bowl", "Victoire", "Défaite", "Égalité", "3e place", "1re place", "+8", "-7", "+0"):
        assert label in response.text
    assert 'method="get" action="/local/tableau-de-bord"' in response.text
    assert "Actualiser" in response.text
    assert {request.url.raw_path for request in requests} == {
        b"/v1/players/%232ABC123", b"/v1/players/%232ABC123/battlelog"
    }
    assert all(request.headers["authorization"] == f"Bearer {TEST_TOKEN}" for request in requests)
    assert TEST_TOKEN not in response.text + caplog.text
    assert "Authorization" not in response.text


def test_refresh_archives_all_items_and_deduplicates_before_display(client_factory, profile, battlelog):
    client, requests = client_factory()
    first = client.get("/local/tableau-de-bord")
    assert first.status_code == 200
    assert "42\u202f137" in first.text
    assert "7 parties archivées" in first.text
    assert first.text.count('<li class="battle-row">') == 5

    replay = client.get("/local/tableau-de-bord?refresh=1")
    assert replay.status_code == 200
    assert "7 parties archivées" in replay.text

    profile["trophies"] = 42145
    battlelog["items"].append({
        "battleTime": "20261205T150500.000Z",
        "battle": {"players": [{"tag": "#2ABC123", "brawler": {"name": "NOUVEAU BRAWLER"}}]},
    })
    response = client.get("/local/tableau-de-bord?refresh=1")
    assert response.status_code == 200
    assert "42\u202f145" in response.text
    assert "NOUVEAU BRAWLER" in response.text
    assert "8 parties archivées" in response.text
    assert response.text.count('<li class="battle-row">') == 5
    assert len(requests) == 6
    assert sum(request.url.path.endswith("/battlelog") for request in requests) == 3


def test_archive_survives_api_failure_and_remains_scoped_to_player(client_factory, monkeypatch):
    client, _ = client_factory()
    with client:
        assert "7 parties archivées" in client.get("/local/tableau-de-bord?refresh=1").text

    offline, _ = client_factory(lambda request: httpx.Response(503))
    with offline:
        response = offline.get("/local/tableau-de-bord?refresh=1")
        assert response.status_code == 200
        assert "Journal en ligne indisponible" in response.text
        assert "Voici les dernières parties archivées." in response.text
        assert "7 parties archivées" in response.text
        assert "Spike" in response.text
        assert response.text.count('<li class="battle-row">') == 5
        assert "Dernière récupération" not in response.text

        monkeypatch.setenv("BRAWL_PLAYER_TAG", "#OTHER")
        other_player = offline.get("/local/tableau-de-bord")
        assert other_player.status_code == 200
        assert "0 parties archivées" in other_player.text
        assert "Spike" not in other_player.text
        assert '<li class="battle-row">' not in other_player.text


def test_archive_error_keeps_successful_battlelog_visible(client_factory, archive_path):
    archive_path.write_text("Fichier de test sans en-tête SQLite", encoding="utf-8")
    client, _ = client_factory()
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert "Archive locale indisponible" in response.text
    assert "Suivi des trophées indisponible" in response.text
    assert "42\u202f137" in response.text
    assert response.text.count('<li class="battle-row">') == 5


def test_trophy_progress_uses_first_profile_across_refreshes(client_factory, profile):
    client, requests = client_factory()
    first_total = profile["trophies"]
    for delta, message in (
        (0, "Suivi commencé aujourd’hui"),
        (0, "Suivi commencé aujourd’hui"),
        (24, "+24 trophées depuis le début du suivi"),
        (-5, "-5 trophées depuis le début du suivi"),
        (0, "0 trophées depuis le début du suivi"),
    ):
        profile["trophies"] = first_total + delta
        response = client.get("/local/tableau-de-bord?refresh=1")
        assert response.status_code == 200
        assert message in response.text

    assert len(requests) == 10
    assert sum(request.url.path.endswith("/battlelog") for request in requests) == 5


@pytest.mark.parametrize("tag", ["2abc123", "#2ABC123", "  #2abc123  "])
def test_tag_normalization(tag):
    assert normalize_tag(tag) == "#2ABC123"


@pytest.mark.parametrize("tag", ["", "#", "##2ABC123", "A B", "A/B", "A?B"])
def test_invalid_tag(tag):
    with pytest.raises(ConfigurationError, match="invalide"):
        normalize_tag(tag)


def test_dotenv_reading_and_reloading(monkeypatch):
    monkeypatch.delenv("BRAWL_API_TOKEN")
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    config.ENV_FILE.write_text(f'BRAWL_API_TOKEN={TEST_TOKEN}\nBRAWL_PLAYER_TAG="#2abc123"\n', encoding="utf-8-sig")
    assert Settings.load().player_tag == "#2ABC123"
    assert Settings.load().token == TEST_TOKEN
    assert TEST_TOKEN not in repr(Settings.load())
    config.ENV_FILE.write_text(f"BRAWL_API_TOKEN={TEST_TOKEN}\nBRAWL_PLAYER_TAG=9xyz\n", encoding="utf-8")
    assert Settings.load().player_tag == "#9XYZ"


@pytest.mark.parametrize("missing", ["BRAWL_API_TOKEN", "BRAWL_PLAYER_TAG", "both"])
def test_missing_configuration_still_renders(client_factory, monkeypatch, missing):
    for name in ("BRAWL_API_TOKEN", "BRAWL_PLAYER_TAG"):
        if missing in ("both", name):
            monkeypatch.delenv(name)
    client, requests = client_factory()
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert "Configuration manquante" in response.text
    assert "Actualiser" in response.text
    assert requests == []


@pytest.mark.parametrize("token", ["votre_token_api_ici", "Bearer jeton", "jeton\nmalformé"])
def test_placeholder_or_invalid_token(client_factory, monkeypatch, token):
    monkeypatch.setenv("BRAWL_API_TOKEN", token)
    client, requests = client_factory()
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert "BRAWL_API_TOKEN" in response.text
    assert token not in response.text
    assert requests == []


@pytest.mark.parametrize("status, message", [
    (401, "Accès refusé"), (403, "adresse IP publique"), (404, "Joueur introuvable"),
    (429, "Trop de requêtes"), (500, "indisponible"), (503, "maintenance"),
    (400, "n’a pas pu traiter"),
])
def test_public_api_errors_do_not_expose_raw_body(client_factory, status, message, caplog):
    client, _ = client_factory(lambda request: httpx.Response(status, json={"message": TEST_TOKEN}))
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert message in response.text
    assert "Actualiser" in response.text
    assert TEST_TOKEN not in response.text + caplog.text


@pytest.mark.parametrize("exception, message", [
    (httpx.ReadTimeout, "met trop de temps"), (httpx.ConnectError, "injoignable")
])
def test_network_errors(client_factory, exception, message):
    def handler(request):
        raise exception("Erreur réseau simulée", request=request)

    client, _ = client_factory(handler)
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert message in response.text


@pytest.mark.parametrize("failed_section", ["profile", "battlelog"])
def test_partial_api_failure_keeps_other_section(client_factory, profile, battlelog, failed_section):
    def handler(request):
        is_battlelog = request.url.path.endswith("/battlelog")
        if is_battlelog == (failed_section == "battlelog"):
            return httpx.Response(503)
        return httpx.Response(200, json=battlelog if is_battlelog else profile)

    client, _ = client_factory(handler)
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    if failed_section == "profile":
        assert "Profil indisponible" in response.text
        assert "Spike" in response.text
        assert "7 parties archivées" in response.text
        assert "Suivi commencé aujourd’hui" not in response.text
    else:
        assert "Historique indisponible" in response.text
        assert "ProutMan" in response.text
        assert "Aucune partie récente" not in response.text
        assert "Suivi commencé aujourd’hui" in response.text
        profile["trophies"] += 24
        assert "+24 trophées depuis le début du suivi" in client.get("/local/tableau-de-bord?refresh=1").text


def test_empty_battlelog(client_factory, profile):
    client, _ = client_factory(lambda request: httpx.Response(
        200, json={"items": []} if request.url.path.endswith("/battlelog") else profile
    ))
    response = client.get("/local/tableau-de-bord")
    assert "ProutMan" in response.text
    assert "Aucune partie récente" in response.text
    assert "Actualiser" in response.text


@pytest.mark.parametrize("payload", [{}, {"items": None}, {"items": "incorrect"}, []])
def test_malformed_battlelog_keeps_profile(client_factory, profile, payload):
    client, _ = client_factory(lambda request: httpx.Response(
        200, json=payload if request.url.path.endswith("/battlelog") else profile
    ))
    response = client.get("/local/tableau-de-bord")
    assert "ProutMan" in response.text
    assert "Historique indisponible" in response.text


def test_invalid_json_keeps_page_usable(client_factory):
    client, _ = client_factory(lambda request: httpx.Response(200, text="<html>Maintenance</html>"))
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert "réponse illisible" in response.text


def test_missing_match_fields_and_unknown_modes(client_factory, profile):
    items = [
        {"battleTime": "20261205T145200.000Z", "battle": {"mode": "newGameMode", "players": [{"tag": "#OTHER", "brawler": {"name": "WRONG"}}]}},
        {"battleTime": "mauvaise-date", "battle": None, "event": None},
        None,
    ]
    client, _ = client_factory(lambda request: httpx.Response(
        200, json={"items": items} if request.url.path.endswith("/battlelog") else profile
    ))
    response = client.get("/local/tableau-de-bord")
    assert response.status_code == 200
    assert "ProutMan" in response.text
    for label in ("New game mode", "Carte non renseignée", "Brawler non renseigné", "Résultat non renseigné", "Non fournie", "Date non renseignée"):
        assert label in response.text
    assert "WRONG" not in response.text
    assert response.text.count('<li class="battle-row">') == 3


def test_duels_and_zero_trophy_change():
    battles = present_battles([{"battle": {
        "players": [{"tag": "#OTHER"}, {"tag": "#2ABC123", "brawlers": [{"name": "COLT"}, {"name": "BIBI"}]}],
        "trophyChange": 0,
    }}], "#2ABC123")
    assert battles[0]["brawlers"] == [{"id": None, "name": "COLT"}, {"id": None, "name": "BIBI"}]
    assert battles[0]["trophy_change"] == "+0"


def test_summer_time_conversion():
    battles = present_battles([{"battleTime": "20260705T145200.000Z"}], "#2ABC123")
    assert battles[0]["time"] == "16:52"
    assert parse_battle_time("20261205T145200Z") is not None
    assert parse_battle_time("2026-12-05T14:52:00Z") is not None
    assert parse_battle_time("2026-12-05T14:52:00") is None


def test_api_text_is_escaped(client_factory, profile, battlelog):
    profile["name"] = '<script>alert("pseudo")</script>'
    battlelog["items"][1]["event"]["map"] = "<img src=x onerror=alert(1)>"
    client, _ = client_factory()
    response = client.get("/local/tableau-de-bord")
    assert "<script>" not in response.text
    assert "<img src=x" not in response.text
    assert "&lt;script&gt;" in response.text
    assert "&lt;img" in response.text


def test_static_assets_and_no_secret_file_access(client_factory):
    client, requests = client_factory()
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/favicon.svg").status_code == 200
    assert client.get("/.env").status_code == 404
    assert client.get("/static/.env").status_code == 404
    assert requests == []
