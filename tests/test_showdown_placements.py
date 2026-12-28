import re
from datetime import datetime, timedelta, timezone
from html import unescape

import pytest

from app.battle_archive import save_battles
from app.showdown_placements import showdown_rank
from app.trophy_map_stats import TrophyMapFilters, read_trophy_map_report

PLAYER = "#2ABC123"
NOW = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)
COLT = {"id": 16000001, "name": "COLT"}
CROW = {"id": 16000012, "name": "CROW"}
FORMATS = {"soloShowdown": 15000944, "duoShowdown": 15000945, "trioShowdown": 15000946}


def _showdown(date, rank=None, *, mode="soloShowdown", map_name="Skull Creek", pick=CROW, change=4):
    battle = {"type": "ranked", "mode": mode, "trophyChange": change}
    if rank is not None:
        battle["rank"] = rank
    player = {"tag": " 2abc123 ", "brawler": pick, "rank": 8}
    other = {"tag": "#OTHER", "brawler": COLT, "rank": 1}
    if mode == "soloShowdown":
        battle["players"] = [other, player]
    else:
        battle["teams"] = [[other], [player]]
    return {
        "battleTime": date.isoformat(),
        "event": {"id": FORMATS.get(mode, 15000944), "mode": mode, "map": map_name},
        "battle": battle,
    }


@pytest.mark.parametrize(("showdown_format", "maximum"), [("solo", 10), ("duo", 5), ("trio", 4)])
def test_valid_rank_bounds_are_specific_to_the_format(showdown_format, maximum):
    assert showdown_rank({"rank": 1}, showdown_format) == 1
    assert showdown_rank({"rank": maximum}, showdown_format) == maximum
    for invalid in (None, 0, -2, maximum + 1, True, 1.0, "1"):
        assert showdown_rank({"rank": invalid}, showdown_format) is None
    assert showdown_rank({}, showdown_format) is None
    assert showdown_rank({"rank": 1}, "") is None


def test_solo_example_counts_missing_ranks_in_volume_and_keeps_empty_places(archive_path):
    save_battles(archive_path, PLAYER, [
        _showdown(NOW - timedelta(minutes=index), rank)
        for index, rank in enumerate([1, 1, 4, 10, None])
    ])

    report = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters(), now=NOW)
    solo, = report.showdown_placements
    assert (solo.format, solo.entries, solo.known) == ("solo", 5, 4)
    assert solo.counts == (2, 0, 0, 1, 0, 0, 0, 0, 0, 1)
    assert (solo.top_one, solo.top_four) == (2, 3)
    assert solo.outcomes == {"victory": 3, "draw": 0, "defeat": 1}


def test_keeps_the_map_total_and_distributes_team_ranks_by_format(archive_path):
    trio = [
        _showdown(NOW - timedelta(minutes=index), rank, mode="trioShowdown", change=change)
        for index, (rank, change) in enumerate([(1, 8), (3, 0), (4, -2)])
    ]
    duo = _showdown(NOW - timedelta(minutes=4), 5, mode="duoShowdown", change=4)
    solo = _showdown(NOW - timedelta(minutes=5), 10, change=-3)
    save_battles(archive_path, PLAYER, trio + [duo, solo])

    selected = TrophyMapFilters(map_name="Skull Creek")
    report = read_trophy_map_report(archive_path, PLAYER, selected, now=NOW)
    assert (report.maps[0].totals.entries, report.maps[0].totals.net_trophies) == (5, 7)
    solo_stats, duo_stats, trio_stats = report.showdown_placements
    assert [row.format for row in report.showdown_placements] == ["solo", "duo", "trio"]
    assert solo_stats.counts[-1] == duo_stats.counts[-1] == 1
    assert duo_stats.counts == (0, 0, 0, 0, 1)
    assert trio_stats.counts == (1, 0, 1, 1)
    assert trio_stats.outcomes == {"victory": 1, "draw": 1, "defeat": 1}
    assert duo_stats.outcomes == {"victory": 0, "draw": 0, "defeat": 1}

    filtered = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters(showdown_format="duo"), now=NOW)
    assert [row.format for row in filtered.showdown_placements] == ["duo"]
    assert filtered.showdown_placements[0].known == 1


def test_placements_use_the_player_brawler_period_and_selected_map(archive_path):
    items = [
        _showdown(NOW - timedelta(days=7), 3, pick=COLT),
        _showdown(NOW - timedelta(days=7, seconds=1), 1, pick=COLT),
        _showdown(NOW - timedelta(minutes=1), 4, pick=CROW),  # Colt est chez l’adversaire.
        _showdown(NOW - timedelta(minutes=2), 1, map_name="Double Trouble", pick=COLT),
        _showdown(NOW - timedelta(minutes=3), 1, pick=COLT, mode="duoShowdown"),
        _showdown(NOW - timedelta(minutes=4), 1, pick=COLT),
    ]
    items[-1]["battle"]["type"] = "soloRanked"
    save_battles(archive_path, PLAYER, items)
    save_battles(archive_path, "#OTHER", [_showdown(NOW, 1, pick=COLT)])

    filters = TrophyMapFilters(period="7", mode="showdown", brawler=str(COLT["id"]),
                               showdown_format="solo", map_name="Skull Creek")
    report = read_trophy_map_report(archive_path, "2abc123", filters, now=NOW)
    solo, = report.showdown_placements
    assert solo.entries == solo.known == 1
    assert solo.counts == (0, 0, 1, 0, 0, 0, 0, 0, 0, 0)
    assert {row.name: row.totals.entries for row in report.maps} == {"Double Trouble": 1, "Skull Creek": 1}


def test_keeps_unknown_formats_and_nonstandard_trio_out_of_the_percentages(archive_path):
    generic = _showdown(NOW, 1, mode="showdown")
    oversize = _showdown(NOW - timedelta(minutes=1), 3, mode="trioShowdown")
    oversize["battle"]["teams"].extend([[{"tag": "#RIVAL"}]] * 3)
    missing = _showdown(NOW - timedelta(minutes=2), mode="trioShowdown")
    save_battles(archive_path, PLAYER, [generic, oversize, missing])

    report = read_trophy_map_report(archive_path, PLAYER, TrophyMapFilters(), now=NOW)
    trio, = report.showdown_placements
    assert report.maps[0].totals.entries == 3
    assert report.showdown_unknown_format == 1
    assert (trio.entries, trio.known) == (2, 0)
    assert report.totals.results.unknown == 3


def test_maps_page_renders_the_examples_after_opening_a_map(client_factory, archive_path):
    save_battles(archive_path, PLAYER, [
        _showdown(NOW - timedelta(minutes=index), rank)
        for index, rank in enumerate([1, 1, 4, 10, None])
    ] + [
        _showdown(NOW - timedelta(minutes=10 + index), rank, mode="trioShowdown")
        for index, rank in enumerate([1, 3, 4])
    ] + [_showdown(NOW - timedelta(minutes=20), 5, mode="duoShowdown")])
    client, requests = client_factory()
    page = client.get("/local/cartes")
    assert page.status_code == 200 and '<figure class="map-preview">' not in page.text
    card = re.search(r'href="([^"]+)"[^>]*>Skull Creek</a>', page.text)
    assert card is not None
    selected = client.get(unescape(card[1]))
    assert selected.status_code == 200
    assert 'src="/cartes/apercu/15000944.webp"' in selected.text
    assert 'alt="Plan de la carte Skull Creek"' in selected.text
    assert '<h2 id="showdown-placements-title">Mes classements en Survivant</h2>' in selected.text

    solo = selected.text.split('aria-labelledby="placements-solo-title"', 1)[1].split("</article>", 1)[0]
    assert "4 classements connus sur 5 parties" in solo
    assert "<dt>Top 1</dt><dd>2/4</dd>" in solo
    assert "<dt>Top 4</dt><dd>3/4</dd>" in solo
    assert re.findall(r'<th scope="row">(\d+)\w+</th>', solo) == [str(rank) for rank in range(1, 11)]
    assert 'max="4" value="0"' in solo and "<td>0 %</td>" in solo and "<td>50 %</td>" in solo
    assert "Victoires · places 1 et 2" not in solo

    duo = client.get("/local/cartes", params={"map": "Skull Creek", "format": "duo"})
    assert 'src="/cartes/apercu/15000945.webp"' in duo.text
    assert 'id="placements-duo-title"' in duo.text and 'id="placements-solo-title"' not in duo.text

    trio = client.get("/local/cartes", params={"map": "Skull Creek", "format": "trio"})
    assert 'id="placements-trio-title"' in trio.text and 'id="placements-duo-title"' not in trio.text
    assert "Victoires · places 1 et 2</dt><dd>1/3</dd>" in trio.text
    assert "Égalités · 3e place</dt><dd>1/3</dd>" in trio.text
    assert "Défaites · 4e place</dt><dd>1/3</dd>" in trio.text
    assert requests == []


def test_maps_page_shows_empty_histogram_and_unavailable_image_without_an_api_call(client_factory, archive_path):
    entry = _showdown(NOW, 11, map_name="Carte inconnue")
    entry["event"]["id"] = 15099999
    save_battles(archive_path, PLAYER, [entry])
    client, requests = client_factory()

    page = client.get("/local/cartes", params={"map": "Carte inconnue"})
    assert page.status_code == 200
    assert "0 classement connu sur 1 partie" in page.text
    assert "Aucun classement exploitable dans ce format." in page.text
    assert "Aperçu de la carte indisponible." in page.text and '<figure class="map-preview">' not in page.text
    assert 'class="placement-chart"' not in page.text
    assert client.get("/cartes/apercu/15099999.webp").status_code == 404
    assert requests == []
