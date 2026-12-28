import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

from app.battle_archive import read_trophy_battles, save_battles
from app.battle_stats import BattleResults
from app.battle_types import is_trophy_battle
from app.trophy_map_stats import TrophyMapFilters, read_trophy_map_report

PLAYER = "#2ABC123"
NOW = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)
COLT = {"id": 16000001, "name": "COLT"}
CROW = {"id": 16000012, "name": "CROW"}
SPIKE = {"id": 16000005, "name": "SPIKE"}


def _entry(date, change=None, *, mode="brawlBall", map_name="Center Stage", brawler=CROW, **fields):
    battle = {"type": "ranked", "mode": mode, "result": "victory", **fields}
    if change is not None:
        battle["trophyChange"] = change
    player = {"tag": " 2abc123 ", "brawler": brawler}
    if mode == "soloShowdown":
        battle["players"] = [{"tag": "#OTHER", "brawler": COLT}, player]
    else:
        battle["teams"] = [[{"tag": "#OTHER", "brawler": COLT}], [player]]
    return {
        "battleTime": date.isoformat() if date is not None else None,
        "event": {"id": 15000132, "mode": mode, "map": map_name},
        "battle": battle,
    }


@pytest.mark.parametrize(("battle", "event", "expected"), [
    ({"type": "ranked", "trophyChange": -4}, {"mode": "heist", "map": "G.G. Mortuary"}, True),
    ({"type": "ranked", "trophyChange": 0}, {"id": 15000132, "mode": "brawlBall", "map": "Center Stage"}, True),
    ({"type": "ranked"}, {"id": 15000132, "mode": "brawlBall", "map": "Center Stage"}, True),
    ({"type": "ranked"}, {"mode": "brawlBall", "map": "Ambiguë"}, False),
    ({"type": "ranked", "trophyChange": 0}, {"id": 0, "mode": "brawlBall", "map": "Création"}, False),
    ({"type": "ranked", "trophyChange": 0}, {"mode": "brawlBall", "map": "Ambiguë"}, False),
    ({"type": "ranked", "trophyChange": True}, {"mode": "brawlBall", "map": "Ambiguë"}, False),
    ({"type": "ranked", "trophyChange": "8"}, {"mode": "brawlBall", "map": "Ambiguë"}, False),
    ({"type": "ranked", "trophyChange": 8}, {"id": 15000132, "mode": "freePlay", "map": "Partie libre"}, False),
    ({"type": "ranked", "trophyChange": 8}, {"id": 0, "mode": "brawlBall", "map": "Création"}, False),
    ({"type": "ranked", "mode": "bossFight", "trophyChange": 0}, {"id": 15000001, "map": "Boss"}, False),
    ({"type": "ranked"}, {"id": 15000001, "mode": "inédit", "map": "Ambiguë"}, False),
    ({"type": "friendly", "trophyChange": 5}, {"id": 15000132, "mode": "brawlBall", "map": "Amicale"}, False),
    ({"type": "soloRanked", "trophyChange": 7}, {"id": 15000132, "mode": "brawlBall", "map": "Classée"}, False),
    ({"type": "teamRanked", "trophyChange": 7}, {"id": 15000132, "mode": "brawlBall", "map": "Classée"}, False),
    ({"type": "challenge", "trophyChange": 7}, {"id": 15000132, "mode": "brawlBall", "map": "Défi"}, False),
    ({"trophyChange": 7}, {"id": 15000132, "mode": "brawlBall", "map": "Ambiguë"}, False),
    (None, None, False),
])
def test_trophy_classification_uses_the_type_and_corroborating_data(battle, event, expected):
    assert is_trophy_battle({"battle": battle, "event": event}) is expected


def test_showdown_formats_share_one_row_and_duo_filters_the_volume_and_gain(archive_path):
    name = "Skull Creek"
    solo = _entry(NOW - timedelta(hours=1), 8, mode="soloShowdown", map_name=name, rank=1, result=None)
    duo = _entry(NOW - timedelta(hours=2), 4, mode="duoShowdown", map_name=name, rank=2, result=None)
    trio = _entry(NOW - timedelta(hours=3), -2, mode="trioShowdown", map_name=name, rank=3, result="defeat")
    duo["event"]["id"] = 15001234
    trio["event"]["id"] = 15001235
    trio["battle"]["mode"] = "showdown"
    save_battles(archive_path, PLAYER, [solo, duo, trio])

    report = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters(map_name=name), now=NOW)
    assert [row.name for row in report.maps] == [name]
    assert report.modes == {"showdown": "Survivant"}
    totals = report.maps[0].totals
    assert (totals.entries, totals.net_trophies, totals.known_changes) == (3, 10, 3)
    assert totals.results == BattleResults(2, 0, 1, 0) and totals.results.winrate == 100
    assert report.comparison[0].totals.results == totals.results
    assert report.comparison[0].name == "Corbac"
    assert report.comparison[0].totals.net_trophies == 10

    filtered = read_trophy_map_report(
        archive_path, PLAYER, TrophyMapFilters(mode="showdown", showdown_format="duo", map_name=name), now=NOW,
    )
    totals = filtered.maps[0].totals
    assert (totals.entries, totals.net_trophies, totals.known_changes) == (1, 4, 1)
    assert filtered.comparison[0].totals.entries == 1
    assert [item["battle"]["rank"] for item in read_trophy_battles(archive_path, PLAYER)] == [1, 2, 3]


def test_distinguishes_partial_unknown_and_zero_gains_and_uses_only_decisive_results(archive_path):
    save_battles(archive_path, PLAYER, [
        _entry(NOW, 8),
        _entry(NOW - timedelta(minutes=1), -8, result="defeat"),
        _entry(NOW - timedelta(minutes=2), 0, result="draw"),
        _entry(NOW - timedelta(minutes=3), rank=1, result=None),
        _entry(NOW - timedelta(minutes=4), map_name="Variation absente", result="draw"),
        _entry(NOW - timedelta(minutes=5), 0, map_name="Variation nulle", result="draw"),
    ])

    report = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters(), now=NOW)
    maps = {row.name: row.totals for row in report.maps}
    assert maps["Center Stage"].entries == 4
    assert maps["Center Stage"].results == BattleResults(victories=1, defeats=1, draws=1, unknown=1)
    assert maps["Center Stage"].results.winrate == 50
    assert (maps["Center Stage"].net_trophies, maps["Center Stage"].known_changes) == (0, 3)
    assert (maps["Variation absente"].net_trophies, maps["Variation absente"].known_changes) == (None, 0)
    assert (maps["Variation nulle"].net_trophies, maps["Variation nulle"].known_changes) == (0, 1)
    assert maps["Variation nulle"].results.winrate is None


def test_report_uses_the_entire_archive_and_only_the_tracked_players_picks(archive_path):
    entries = [_entry(NOW - timedelta(minutes=i), 8, brawler=CROW) for i in range(25)]
    entries += [
        _entry(NOW - timedelta(days=8), 3, brawler=COLT),
        _entry(NOW - timedelta(days=9), 40, type="teamRanked", brawler=SPIKE),
        _entry(NOW - timedelta(days=10), 90, type="friendly", brawler=SPIKE),
    ]
    save_battles(archive_path, PLAYER, entries)
    save_battles(archive_path, "#OTHER", [_entry(NOW, 99, map_name="Autre joueur")])

    report = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters(brawler=str(COLT["id"]), map_name="Center Stage"))
    assert set(report.brawlers.values()) == {"Colt", "Corbac"}
    assert [(row.name, row.totals.entries, row.totals.net_trophies) for row in report.maps] == [("Center Stage", 1, 3)]
    assert [(row.name, row.totals.entries) for row in report.comparison] == [("Corbac", 25), ("Colt", 1)]


def test_duels_keep_the_gain_at_match_level_and_deduplicate_the_players_picks(archive_path):
    duel = _entry(NOW, 12, mode="duels", map_name="No Surrender")
    duel["event"]["mode"] = "tagTeam"
    duel["battle"].pop("teams")
    duel["battle"]["players"] = [
        {"tag": "#OTHER", "brawlers": [{"id": 16000000, "name": "SHELLY"}]},
        {"tag": PLAYER, "brawlers": [COLT, CROW, SPIKE]},
    ]
    duel["battle"]["starPlayer"] = {"tag": PLAYER, "brawler": COLT}
    save_battles(archive_path, PLAYER, [duel])

    report = read_trophy_map_report(
        archive_path, PLAYER, TrophyMapFilters(mode="duels", brawler=str(COLT["id"]), map_name="No Surrender"),
    )
    totals = report.maps[0].totals
    assert (totals.entries, totals.net_trophies) == (1, 12)
    assert report.comparison_has_duels
    assert [row.name for row in report.comparison] == ["Colt", "Corbac", "Spike"]
    for row in report.comparison:
        assert row.totals.entries == row.totals.results.victories == 1
        assert row.totals.net_trophies is None


def test_combined_period_and_mode_use_the_same_scope_in_the_comparison(archive_path):
    start = NOW - timedelta(days=7)
    save_battles(archive_path, PLAYER, [
        _entry(start, 5),
        _entry(start - timedelta(microseconds=1), 200),
        _entry(start + timedelta(hours=1), 8, brawler=SPIKE),
        _entry(NOW - timedelta(days=1), 200, mode="heist"),
        _entry(NOW + timedelta(seconds=1), 200),
        _entry(None, 200),
    ])
    filters = TrophyMapFilters(period="7", mode="brawlBall", brawler=str(CROW["id"]), map_name="Center Stage")
    report = read_trophy_map_report(archive_path, PLAYER, filters, now=NOW)
    assert report.maps[0].totals.net_trophies == 5
    assert [(row.name, row.totals.net_trophies) for row in report.comparison] == [("Corbac", 5), ("Spike", 8)]
    thirty = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters(period="30", mode="brawlBall"), now=NOW)
    assert thirty.maps[0].totals.net_trophies == 213


def test_missing_archive_is_read_only_and_explained_by_the_report(archive_path):
    report = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters())
    assert not report.archive_has_trophy_maps and not report.maps
    assert not archive_path.exists()


def test_maps_page_groups_survivor_formats_and_preserves_filters_in_links(client_factory, archive_path):
    client, requests = client_factory()
    now = datetime.now(timezone.utc)
    name = "Skull Creek"
    save_battles(archive_path, PLAYER, [
        _entry(now - timedelta(minutes=1), 8, mode="soloShowdown", map_name=name, rank=1),
        _entry(now - timedelta(minutes=2), 4, mode="duoShowdown", map_name=name, rank=2),
        _entry(now - timedelta(minutes=3), -2, mode="trioShowdown", map_name=name, rank=3, brawler=SPIKE),
    ])
    filters = {"period": "30", "mode": "showdown", "format": ""}

    page = client.get("/local/cartes", params=filters)
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert page.text.count(">Skull Creek</a>") == 1
    assert '<span class="mobile-label" aria-hidden="true">Entrées</span>3' in page.text
    assert '<strong class="positive">+10</strong>' in page.text
    assert '<option value="" selected>Tous</option>' in page.text
    link = re.search(r'href="([^"]+)"[^>]*>Skull Creek</a>', page.text)
    assert link is not None
    target = unescape(link[1])
    assert parse_qs(urlsplit(target).query, keep_blank_values=True) == {
        "period": ["30"], "mode": ["showdown"], "brawler": [""], "format": [""], "map": [name],
    }
    comparison = client.get(target)
    assert '<h2 id="map-comparison-title">Mes brawlers sur Skull Creek</h2>' in comparison.text
    assert 'src="/static/brawler-portraits/16000012.webp"' in comparison.text
    assert ">Corbac</a>" in comparison.text and ">Spike</a>" in comparison.text
    assert '<input type="hidden" name="map" value="Skull Creek">' in comparison.text
    assert "100 % · 2/2" in comparison.text.split('id="classements-survivant"', 1)[0]

    duo = client.get("/local/cartes", params={**filters, "format": "duo", "map": name, "brawler": "16000012"})
    assert '<span class="mobile-label" aria-hidden="true">Entrées</span>1' in duo.text
    assert '<strong class="positive">+4</strong>' in duo.text
    assert '<option value="duo" selected>Duo</option>' in duo.text
    assert 'aria-current="true">Corbac</a>' in duo.text
    assert requests == []


def test_maps_page_shows_trophy_coverage_and_compares_other_brawlers_with_filter_selected(client_factory, archive_path):
    client, requests = client_factory()
    now = datetime.now(timezone.utc)
    save_battles(archive_path, PLAYER, [
        _entry(now, 0),
        _entry(now - timedelta(minutes=1), result="defeat"),
        _entry(now - timedelta(minutes=2), 8, brawler=SPIKE),
        _entry(now - timedelta(minutes=3), map_name="Sans variation", result="draw"),
        _entry(now - timedelta(minutes=4), 500, map_name="Carte classée", type="soloRanked"),
        _entry(now - timedelta(minutes=5), brawler=SPIKE),
    ])
    page = client.get("/local/cartes", params={"map": "Center Stage", "brawler": str(CROW["id"])})
    assert page.status_code == 200
    assert '<strong>0</strong>' in page.text
    assert "1 / 2 entrées avec variation connue" in page.text
    assert "Variation inconnue" in page.text
    assert "50 % · 1/2" in page.text
    assert "Carte classée" not in page.text and ">Colt</a>" not in page.text
    assert 'aria-current="true">Corbac</a>' in page.text
    assert ">Spike</a>" in page.text
    assert page.text.count("data-sortable") == 2
    assert page.text.count('data-sort-type="text"') == 2
    gain_keys = re.findall(
        r'data-sort-value="([^"]*)"><span class="mobile-label" aria-hidden="true">Trophées nets</span>', page.text,
    )
    assert gain_keys == ["0", "", "0", "8"]
    assert re.search(r'data-sort-value="50\.0">\s*<strong>50 % · 1/2</strong>', page.text)
    assert requests == []


def test_maps_page_works_without_token_and_distinguishes_empty_states(client_factory, archive_path, monkeypatch):
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()
    assert "Aucune partie à trophées reconnue avec une carte" in client.get("/local/cartes").text
    assert not archive_path.exists()
    save_battles(archive_path, PLAYER, [_entry(NOW, 4)])
    assert "Aucune partie à trophées ne correspond aux filtres" in client.get("/local/cartes?format=duo").text
    assert 'href="/local/modes">Modes</a>' in client.get("/local/tableau-de-bord").text
    assert requests == []
