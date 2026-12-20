import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, urlsplit

from app import config
from app.battle_archive import save_battles

PLAYER = "#2ABC123"
COLT = {"id": 16000001, "name": "COLT"}
SHELLY = {"id": 16000000, "name": "SHELLY"}
SPIKE = {"id": 16000005, "name": "SPIKE"}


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

    response = client.get("/local/ranked")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert 'href="/local/tableau-de-bord">Retour au tableau de bord</a>' in response.text
    assert "Brawlball" in response.text
    assert "Hors-jeu" in response.text
    assert "05/12/2026<span>15:20" in response.text
    assert "Shelly" in response.text
    assert "Victoire" in response.text
    assert "Résultat non renseigné" in response.text
    assert response.text.index("Autre carte classée") < response.text.index("Carte classée")
    assert "Colt" not in response.text
    assert "Carte à trophées" not in response.text
    assert requests == []


def test_ranked_history_is_linked_from_home_and_has_a_clear_empty_state(client_factory):
    client, requests = client_factory()
    assert '<a href="/local/ranked">Classé</a>' in client.get("/local/tableau-de-bord").text

    response = client.get("/local/ranked")
    assert response.status_code == 200
    assert "Aucune entrée classée reconnue dans l’archive" in response.text
    assert len(requests) == 2


def test_ranked_history_reports_configuration_or_read_errors(client_factory, archive_path, monkeypatch):
    client, requests = client_factory()
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    assert "Renseigne BRAWL_PLAYER_TAG" in client.get("/local/ranked").text

    monkeypatch.setenv("BRAWL_PLAYER_TAG", PLAYER)
    archive_path.write_bytes(b"fichier de test invalide")
    assert "Archive locale indisponible" in client.get("/local/ranked").text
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

    response = client.get("/local/ranked", params={"period": "7", "brawler": "16000001", "mode": "brawlBall", "map": "Backyard Bowl"})
    assert response.status_code == 200
    assert '<option value="7" selected>7 jours</option>' in response.text
    assert '<option value="16000001" selected>Colt</option>' in response.text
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
    assert 'href="/local/ranked">Réinitialiser</a>' in response.text

    reset = client.get("/local/ranked")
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

    report = client.get("/local/ranked")
    assert "<dt>Égalités</dt><dd>1</dd>" in report.text
    assert "<dt>Résultats inconnus</dt><dd>1</dd>" in report.text
    assert "<strong>—</strong>" in report.text
    assert "Résultat non renseigné" in report.text
    assert "entrées décisives" not in report.text

    filtered = client.get("/local/ranked", params={"map": "Carte hors filtre"})
    assert '<option value="Carte hors filtre" selected>Carte hors filtre</option>' in filtered.text
    assert "<dt>Entrées classées</dt><dd>0</dd>" in filtered.text
    assert "Aucune entrée classée ne correspond aux filtres" in filtered.text
    assert "Aucune entrée classée reconnue dans l’archive" not in filtered.text
    assert requests == []


def test_comparison_links_change_sort_or_brawler_and_keep_the_map_mode_and_period(client_factory, archive_path):
    client, requests = client_factory()
    now = datetime.now(timezone.utc)
    results = ["victory"] * 6 + ["defeat"] * 4 + ["draw"] * 2
    items = [_classed_entry(now - timedelta(hours=i + 1), result) for i, result in enumerate(results)]
    items.extend([
        _classed_entry(now - timedelta(minutes=1), "victory", brawler=SPIKE),
        _classed_entry(now - timedelta(minutes=2), "defeat", map_name="Safe Zone"),
        _classed_entry(now - timedelta(minutes=3), "defeat", mode="heist"),
        _classed_entry(now - timedelta(days=8), "defeat", brawler=SHELLY),
    ])
    save_battles(archive_path, PLAYER, items)
    filters = {"period": "7", "mode": "brawlBall", "map": "Backyard Bowl"}

    volume = client.get("/local/ranked", params=filters)
    assert volume.status_code == 200
    assert "Mes brawlers sur cette carte" in volume.text
    assert "<strong>60 % · 6/10</strong>" in volume.text
    assert "<strong>100 % · 1/1</strong>" in volume.text
    assert 'aria-labelledby="ranked-comparison-title" data-sortable' in volume.text
    assert re.search(r'data-sort-value="60\.0">\s*<strong>60 % · 6/10</strong>', volume.text)
    assert volume.text.index(">Colt</a>") < volume.text.index(">Spike</a>")
    assert volume.text.count('class="battle-row"') == 13
    sort_link = re.search(r'<a href="([^"]+)"[^>]*>Taux de victoire</a>', volume.text)
    assert sort_link is not None
    winrate = client.get(unescape(sort_link[1]))
    assert winrate.status_code == 200
    assert winrate.text.index(">Spike</a>") < winrate.text.index(">Colt</a>")

    colt_link = re.search(r'<a class="brawler-link" href="([^"]+)"[^>]*>Colt</a>', winrate.text)
    assert colt_link is not None
    target = unescape(colt_link[1])
    assert parse_qs(urlsplit(target).query) == {
        key: [value] for key, value in {**filters, "brawler": "16000001", "comparison_sort": "winrate"}.items()
    }

    selected = client.get(target)
    assert selected.status_code == 200
    assert '<option value="16000001" selected>Colt</option>' in selected.text
    assert 'aria-current="true">Colt</a>' in selected.text
    assert selected.text.count('class="comparison-selected"') == 1
    assert selected.text.index(">Spike</a>") < selected.text.index(">Colt</a>")
    assert "<dt>Entrées classées</dt><dd>12</dd>" in selected.text
    assert selected.text.count('class="battle-row"') == 12
    assert selected.text.count("<span>Colt</span></span>") == 12
    assert requests == []


def test_comparison_works_without_a_map_and_handles_unknown_or_empty_results(client_factory, archive_path):
    client, requests = client_factory()
    now = datetime.now(timezone.utc)
    save_battles(archive_path, PLAYER, [
        _classed_entry(now, None, brawler=SPIKE),
        _classed_entry(now - timedelta(minutes=1), "draw", brawler=SPIKE),
    ])

    without_map = client.get("/local/ranked")
    assert "Mes brawlers" in without_map.text and ">Spike</a>" in without_map.text
    assert 'id="ranked-comparison-title"' in without_map.text

    with_map = client.get("/local/ranked", params={"map": "Backyard Bowl"})
    assert "Mes brawlers sur cette carte" in with_map.text
    assert re.search(r'class="comparison-rate" role="cell" data-sort-value="">\s*<span class="muted">—</span>', with_map.text)
    assert '<span class="mobile-label" aria-hidden="true">Égalités</span>1' in with_map.text
    assert '<span class="mobile-label" aria-hidden="true">Inconnus</span>1' in with_map.text

    no_rows = client.get("/local/ranked", params={"map": "Safe Zone"})
    assert "Aucun brawler identifié sur cette carte" in no_rows.text
    assert 'class="roster-table ranked-comparison-table"' not in no_rows.text
    assert requests == []


def test_ranked_modes_maps_and_brawlers_use_all_filtered_games(client_factory, archive_path):
    now = datetime.now(timezone.utc)
    items = [
        _classed_entry(now - timedelta(minutes=i), ("victory", "defeat", "draw")[i % 3])
        for i in range(300)
    ]
    items.append(_classed_entry(now - timedelta(hours=6), "victory", mode="heist", brawler=SPIKE))
    items.append(_classed_entry(now - timedelta(days=8), "victory", map_name="Safe Zone"))
    items[0]["event"]["id"] = 15000024
    trophy = _classed_entry(now - timedelta(days=1), "victory", map_name="Safe Zone")
    trophy["battle"]["type"] = "ranked"
    save_battles(archive_path, PLAYER, items + [trophy])
    client, calls = client_factory()
    page = client.get("/local/ranked?period=7&comparison_sort=wins")
    report = page.context["report"]
    assert report.totals.total == 301 and len(report.recent) == 20
    assert [row.totals.victories for row in report.comparison] == [100, 1]
    assert [row.totals.total for row in report.mode_rows] == [300, 1]
    assert [row.mode for row in report.map_rows] == ["brawlBall", "heist"]
    assert report.map_rows[0].totals == report.mode_rows[0].totals == report.comparison[0].totals
    assert report.map_rows[0].totals.winrate == 50
    assert "mode-icons/brawlBall.webp" in page.text and "Détails" in page.text
    assert 'id="ranked-cartes"' not in page.text
    assert page.text.index('id="ranked-modes"') < page.text.index('id="coequipiers"')
    href = re.search(r'href="([^"]+#ranked-cartes)"', page.text)
    by_mode = client.get(unescape(href[1]))
    assert "15000024" in by_mode.text and 'id="ranked-cartes"' in by_mode.text
    assert len(by_mode.context["report"].comparison) == 1
    assert len(by_mode.context["report"].map_rows) == 1
    assert by_mode.context["report"].totals.total == 300
    href = re.search(r'href="([^"]+#comparaison-brawlers)"', by_mode.text.split('id="ranked-cartes"')[1])
    by_map = client.get(unescape(href[1]))
    assert by_map.context["filters"].map_name == "Backyard Bowl"
    assert by_map.context["filters"].period == "7" and not calls
