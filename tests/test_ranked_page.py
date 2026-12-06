from datetime import datetime, timedelta, timezone

from app import config
from app.battle_archive import save_battles

PLAYER = "#2ABC123"
COLT = {"id": 16000001, "name": "COLT"}
SHELLY = {"id": 16000000, "name": "SHELLY"}


def _classed_entry(date, result, *, mode="brawlBall", map_name="Backyard Bowl", brawler=None):
    return {
        "battleTime": date.isoformat(),
        "event": {"mode": mode, "map": map_name},
        "battle": {
            "type": "soloRanked",
            "result": result,
            "teams": [
                [{"tag": "#OTHER", "brawler": COLT}],
                [{"tag": PLAYER, "brawler": brawler if brawler is not None else COLT}],
            ],
        },
    }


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
    assert "Aucune entrée classée reconnue dans l’archive" in response.text
    assert len(requests) == 2


def test_ranked_history_reports_configuration_or_read_errors(client_factory, archive_path, monkeypatch):
    client, requests = client_factory()
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    assert "Renseigne BRAWL_PLAYER_TAG" in client.get("/ranked").text

    monkeypatch.setenv("BRAWL_PLAYER_TAG", PLAYER)
    archive_path.write_bytes(b"fichier de test invalide")
    assert "Archive locale indisponible" in client.get("/ranked").text
    assert requests == []


def test_ranked_page_matches_the_same_four_filters_for_totals_and_rows(client_factory, archive_path):
    client, requests = client_factory()
    now = datetime.now(timezone.utc)
    results = ["victory"] * 6 + ["defeat"] * 4 + ["draw"] * 2
    items = [_classed_entry(now - timedelta(hours=i + 1), result) for i, result in enumerate(results)]
    items.extend([
        _classed_entry(now - timedelta(minutes=5), "victory", brawler=SHELLY),
        _classed_entry(now - timedelta(minutes=6), "victory", mode="heist"),
        _classed_entry(now - timedelta(minutes=7), "victory", map_name="Autre carte"),
        *[_classed_entry(now - timedelta(days=i), "defeat") for i in range(8, 16)],
        _classed_entry(now - timedelta(days=60), "victory", map_name="Carte ancienne"),
    ])
    save_battles(archive_path, PLAYER, items)

    response = client.get("/ranked", params={"period": "7", "brawler": "16000001", "mode": "brawlBall", "map": "Backyard Bowl"})
    assert response.status_code == 200
    assert '<option value="7" selected>7 jours</option>' in response.text
    assert '<option value="16000001" selected>COLT</option>' in response.text
    assert '<option value="brawlBall" selected>Brawlball</option>' in response.text
    assert '<option value="Backyard Bowl" selected>Backyard Bowl</option>' in response.text
    assert '<option value="Carte ancienne">Carte ancienne</option>' in response.text
    assert "<dt>Entrées classées</dt><dd>12</dd>" in response.text
    assert "<strong>60 %</strong>" in response.text
    assert "· 6 sur 10 entrées décisives" in response.text
    assert response.text.count('class="battle-row"') == 12
    assert response.text.count('class="result result-victory"') == 6
    assert response.text.count('class="result result-defeat"') == 4
    assert response.text.count('class="result result-draw"') == 2
    assert 'href="/ranked">Réinitialiser</a>' in response.text

    reset = client.get("/ranked")
    assert '<option value="all" selected>Tout l’historique</option>' in reset.text
    assert "<dt>Entrées classées</dt><dd>24</dd>" in reset.text
    assert '<span class="count">20 / 24</span>' in reset.text
    assert reset.text.count('class="battle-row"') == 20
    assert requests == []


def test_ranked_page_distinguishes_empty_filters_and_an_unknown_winrate(client_factory, archive_path):
    client, requests = client_factory()
    now = datetime.now(timezone.utc)
    unknown = _classed_entry(now - timedelta(minutes=2), None)
    unknown["battle"]["rank"] = 1
    save_battles(archive_path, PLAYER, [
        _classed_entry(now - timedelta(minutes=1), "draw"),
        unknown,
    ])

    report = client.get("/ranked")
    assert "<dt>Égalités</dt><dd>1</dd>" in report.text
    assert "<dt>Résultats inconnus</dt><dd>1</dd>" in report.text
    assert "<strong>—</strong>" in report.text
    assert "Résultat non renseigné" in report.text
    assert "entrées décisives" not in report.text

    filtered = client.get("/ranked", params={"map": "Carte hors filtre"})
    assert '<option value="Carte hors filtre" selected>Carte hors filtre</option>' in filtered.text
    assert "<dt>Entrées classées</dt><dd>0</dd>" in filtered.text
    assert "Aucune entrée classée ne correspond aux filtres" in filtered.text
    assert "Aucune entrée classée reconnue dans l’archive" not in filtered.text
    assert requests == []
