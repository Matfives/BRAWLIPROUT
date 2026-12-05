from app import config
from app.battle_archive import save_battles

PLAYER = "#2ABC123"


def test_ranked_page_uses_only_the_archive_and_displays_the_players_brawler(
    client_factory, archive_path, monkeypatch
):
    client, requests = client_factory()
    monkeypatch.delenv("BRAWL_API_TOKEN")
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    config.ENV_FILE.write_text('BRAWL_PLAYER_TAG="2abc123"\n', encoding="utf-8")
    opponent = {"tag": "#OTHER", "brawler": {"id": 16000001, "name": "COLT"}}
    player = {"tag": "2abc123", "brawler": {"id": 16000000, "name": "SHELLY"}}
    save_battles(archive_path, PLAYER, [
        {
            "battleTime": "20261205T142000.000Z",
            "event": {"mode": "brawlBall", "map": "Carte classée"},
            "battle": {"type": "soloRanked", "result": "victory", "teams": [[opponent], [player]], "starPlayer": opponent},
        },
        {
            "battleTime": "20261205T143000.000Z",
            "event": {"mode": "knockout", "map": "Autre carte classée"},
            "battle": {"type": "teamRanked"},
        },
        {
            "battleTime": "20261205T144000.000Z",
            "event": {"mode": "brawlBall", "map": "Carte à trophées"},
            "battle": {"type": "ranked", "trophyChange": 8, "teams": [[opponent], [player]]},
        },
    ])

    response = client.get("/ranked")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert 'href="/">Retour à l’accueil</a>' in response.text
    assert "Brawlball" in response.text
    assert "Hors-jeu" in response.text
    assert "05/12/2026<span>15:20" in response.text
    assert "SHELLY" in response.text
    assert "Victoire" in response.text
    assert "Résultat non renseigné" in response.text
    assert response.text.index("Autre carte classée") < response.text.index("Carte classée")
    assert "COLT" not in response.text
    assert "Carte à trophées" not in response.text
    assert requests == []


def test_ranked_history_is_linked_from_home_and_has_a_clear_empty_state(client_factory):
    client, requests = client_factory()
    assert '<a href="/ranked">Classé</a>' in client.get("/").text

    response = client.get("/ranked")
    assert response.status_code == 200
    assert "Aucune partie classée archivée" in response.text
    assert len(requests) == 2


def test_ranked_history_reports_configuration_or_read_errors(client_factory, archive_path, monkeypatch):
    client, requests = client_factory()
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    assert "Renseigne BRAWL_PLAYER_TAG" in client.get("/ranked").text

    monkeypatch.setenv("BRAWL_PLAYER_TAG", PLAYER)
    archive_path.write_bytes(b"fichier de test invalide")
    assert "Archive locale indisponible" in client.get("/ranked").text
    assert requests == []
