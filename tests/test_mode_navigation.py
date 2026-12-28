import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

from app.battle_archive import save_battles

PLAYER = "#2ABC123"
COLT = {"id": 16000001, "name": "COLT"}
CROW = {"id": 16000012, "name": "CROW"}
SPIKE = {"id": 16000005, "name": "SPIKE"}
NO_PREVIEW = "Sans aperçu / Étage & plus"


@pytest.fixture
def played_modes(archive_path):
    now = datetime.now(timezone.utc)

    def battle(days, mode, map_id, name, change, pick, *, minutes=0, rank=None, result=None, kind="ranked"):
        player = {"tag": PLAYER, "brawler": pick}
        opponent = {"tag": "#OTHER", "brawler": COLT}
        return {
            "battleTime": (now - timedelta(days=days, minutes=minutes)).isoformat(),
            "event": {"mode": mode, "id": map_id, "map": name},
            "battle": {
                "type": kind, "mode": mode, "trophyChange": change, "rank": rank, "result": result,
                "teams": [[opponent], [player]],
            },
        }

    save_battles(archive_path, PLAYER, [
        battle(1, "soloShowdown", 15000944, "Skull Creek", 8, CROW, rank=1),
        battle(2, "duoShowdown", 15000945, "Skull Creek", 4, COLT, rank=2),
        battle(3, "trioShowdown", 15000946, "Skull Creek", -2, CROW, rank=4),
        battle(10, "duoShowdown", 15000945, "Skull Creek", 9, COLT, rank=3),
        battle(4, "soloShowdown", 15000965, "Double Trouble", 2, CROW, rank=3),
        # L’archive simulée donne le même titre à des événements de deux modes.
        battle(1, "brawlBall", 15000132, "Skull Creek", -6, SPIKE, minutes=10, result="defeat"),
        battle(2, "brawlBall", 15099999, NO_PREVIEW, 6, COLT, minutes=10, result="victory"),
        battle(3, "brawlBall", None, None, 2, COLT, minutes=10),
        battle(1, "gemGrab", 15000002, "Mine", 7, COLT, minutes=20, kind="soloRanked"),
    ])
    save_battles(archive_path, "#OTHER", [battle(1, "heist", 15000011, "Braquage", 8, COLT)])


def test_modes_group_all_showdown_formats_and_count_only_distinct_played_maps(client_factory, played_modes):
    client, requests = client_factory()
    response = client.get("/local/modes")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert [(row.key, row.name, row.entries, row.map_count) for row in response.context["report"].mode_rows] == [
        ("showdown", "Survivant", 5, 2),
        ("brawlBall", "Brawl Ball", 3, 2),
    ]

    survivor, ball = response.context["report"].mode_rows
    assert survivor.first_places == 1
    assert (ball.results.victories, ball.results.defeats, ball.results.unknown) == (1, 1, 1)
    assert 'Top 1 <b>1</b>' in response.text
    for row in (survivor, ball):
        src = f"/static/mode-icons/{row.key}.webp"
        assert f'src="{src}"' in response.text
        assert client.get(src).headers["content-type"] == "image/webp"

    showdown = client.get("/local/modes/showdown").context["report"]
    assert (showdown.totals.entries, showdown.totals.net_trophies) == (5, 21)
    assert showdown.totals.results == survivor.results
    assert survivor.results.winrate == 75 and survivor.results.draws == 1
    assert [(row.name, row.totals.entries, row.map_ids) for row in showdown.maps] == [
        ("Skull Creek", 4, (15000944, 15000945, 15000946)),
        ("Double Trouble", 1, (15000965,)),
    ]
    assert client.get("/local/modes/heist").status_code == 404
    assert requests == []


def test_homonymous_maps_use_separate_totals_brawlers_and_previews(client_factory, played_modes):
    client, requests = client_factory()
    params = {"map": "Skull Creek"}
    showdown = client.get("/local/modes/showdown/carte", params=params)
    brawl_ball = client.get("/local/modes/brawlBall/carte", params=params)
    assert showdown.status_code == brawl_ball.status_code == 200
    showdown_report, ball_report = (page.context["report"] for page in (showdown, brawl_ball))
    assert (showdown_report.totals.entries, showdown_report.totals.net_trophies) == (4, 19)
    assert {row.name for row in showdown_report.comparison} == {"Corbac", "Colt"}
    assert (ball_report.totals.entries, ball_report.totals.net_trophies, ball_report.totals.results.winrate) == (1, -6, 0)
    assert [row.name for row in ball_report.comparison] == ["Spike"]
    assert showdown.context["map_preview"].image == 15000944
    assert brawl_ball.context["map_preview"].image == 15000132
    assert client.get("/local/modes/brawlBall/carte", params={"map": "Double Trouble"}).status_code == 404
    assert requests == []


def test_mode_filters_scope_the_totals_map_rows_and_placements(client_factory, played_modes):
    client, requests = client_factory()
    params = {"period": "7", "brawler": str(COLT["id"]), "format": "duo"}
    mode = client.get("/local/modes/showdown", params=params).context["report"]
    card = client.get("/local/modes/showdown/carte", params={**params, "map": "Skull Creek"})
    assert card.status_code == 200
    report = card.context["report"]
    assert (mode.totals.entries, mode.totals.net_trophies) == (1, 4)
    assert [(row.name, row.totals.entries) for row in mode.maps] == [("Skull Creek", 1)]
    assert (report.totals.entries, report.totals.net_trophies) == (1, 4)
    duo, = report.showdown_placements
    assert duo.counts == (0, 1, 0, 0, 0)
    assert card.context["map_preview"].image == 15000945
    assert requests == []


def test_legacy_filtered_maps_link_preserves_its_scope(client_factory, played_modes):
    client, requests = client_factory()
    params = {"mode": "showdown", "map": "Skull Creek", "period": "7", "format": "duo",
              "brawler": str(COLT["id"])}
    legacy = client.get("/local/cartes", params=params)
    assert legacy.status_code == 200
    report = legacy.context["report"]
    assert (report.selected_map, report.totals.entries, report.totals.net_trophies) == ("Skull Creek", 1, 4)
    assert legacy.context["map_preview"].image == 15000945
    assert '<h2 id="map-comparison-title">Mes brawlers sur Skull Creek</h2>' in legacy.text
    assert "Bilan par carte" in legacy.text and 'id="placements-duo-title"' in legacy.text
    global_report = client.get("/local/cartes", params={"map": "Skull Creek"}).context["report"]
    assert (global_report.totals.entries, global_report.totals.net_trophies) == (5, 13)
    assert client.get("/cartes/apercu/15000945.webp").headers["content-type"] == "image/webp"
    assert requests == []


def _map_links(html):
    return {
        unescape(name): unescape(url)
        for url, name in re.findall(r'<a class="mode-map-link" href="([^"]+)">.*?<h3>(.*?)</h3>', html, re.S)
    }


def test_mode_links_and_breadcrumb_restore_period_brawler_and_format(client_factory, played_modes):
    client, requests = client_factory()
    modes = client.get("/local/modes")
    assert 'href="/local/cartes">Bilan global par carte</a>' in modes.text
    assert modes.text.count('href="/local/modes/showdown"') == 1
    assert "5 parties · 2 cartes" in modes.text
    assert modes.text.index('href="/local/modes/showdown"') < modes.text.index('href="/local/modes/brawlBall"')

    params = {"period": "7", "brawler": str(COLT["id"]), "format": "duo"}
    mode = client.get("/local/modes/showdown", params=params)
    assert 'src="/cartes/apercu/15000945.webp"' in mode.text
    assert "Taux de victoire" in mode.text and "100 % · 1/1" in mode.text
    assert "Bilan du mode" in mode.text and "Cartes jouées" in mode.text
    links = _map_links(mode.text)
    assert list(links) == ["Skull Creek"]
    detail = client.get(links["Skull Creek"])
    assert urlsplit(links["Skull Creek"]).path == "/local/modes/showdown/carte"
    assert parse_qs(urlsplit(links["Skull Creek"]).query) == {key: [value] for key, value in (params | {"map": "Skull Creek"}).items()}
    assert detail.status_code == 200 and '<h1 id="page-title">Skull Creek</h1>' in detail.text
    assert 'alt="Plan de la carte Skull Creek"' in detail.text and "Bilan de la carte" in detail.text
    assert 'src="/static/brawler-portraits/16000001.webp"' in detail.text
    assert 'id="placements-duo-title"' in detail.text and 'id="placements-solo-title"' not in detail.text
    assert 'name="map" value="Skull Creek"' in detail.text

    breadcrumb = detail.text.split('aria-label="Fil d’Ariane"', 1)[1].split("</nav>", 1)[0]
    link = re.search(r'href="([^"]+)">Survivant</a>', breadcrumb)
    assert link and 'aria-current="page"' in breadcrumb
    index_url = unescape(re.search(r'href="([^"]+)">Modes</a>', breadcrumb)[1])
    index = client.get(index_url)
    assert index.url.path == "/local/modes" and dict(index.url.params) == params
    row = next(row for row in index.context["report"].mode_rows if row.key == "showdown")
    assert row.entries == 1
    assert '/local/modes/showdown?period=7' in index.text
    back_url = unescape(link[1])
    assert urlsplit(back_url).path == "/local/modes/showdown"
    assert parse_qs(urlsplit(back_url).query) == {key: [value] for key, value in params.items()}
    back = client.get(back_url)
    assert 'value="7" selected' in back.text
    assert 'value="16000001" selected' in back.text and 'value="duo" selected' in back.text
    assert _map_links(back.text) == links and requests == []


def test_map_without_preview_still_opens_and_only_lists_cards_from_the_selected_mode(client_factory, played_modes):
    client, requests = client_factory()
    page = client.get("/local/modes/brawlBall")
    assert "Aperçu indisponible" in page.text and "Taux de victoire" in page.text
    assert 'name="format"' not in page.text
    links = _map_links(page.text)
    assert set(links) == {NO_PREVIEW, "Skull Creek"}
    detail = client.get(links[NO_PREVIEW])
    assert detail.status_code == 200 and NO_PREVIEW in unescape(detail.text)
    assert "Aperçu de la carte indisponible." in detail.text
    assert "100 % · 1/1" in detail.text and "Mes brawlers sur" in detail.text
    assert 'id="classements-survivant"' not in detail.text and requests == []

def test_index_matches_full_report_without_loading_picks(client_factory, played_modes, monkeypatch):
    from app import trophy_map_stats

    client, calls = client_factory()
    page = client.get("/local/cartes")
    assert page.context["map_previews"][NO_PREVIEW] is None
    assert 'class="map-thumb"' in page.text and '/cartes/apercu/' in page.text
    assert '#comparaison-carte' in page.text

    def unexpected(*args):
        pytest.fail("L’index des modes ne nécessite aucune sélection de brawler")

    monkeypatch.setattr(trophy_map_stats, "brawler_picks", unexpected)
    index = client.get("/local/modes")
    assert index.context["report"].mode_rows == page.context["report"].mode_rows
    assert "Du plus joué au moins joué" in index.text
    assert not calls
