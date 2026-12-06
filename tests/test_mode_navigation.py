from datetime import datetime, timedelta, timezone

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
        battle(4, "soloShowdown", 15000004, "Double Trouble", 2, CROW, rank=3),
        battle(1, "brawlBall", 15000132, "Skull Creek", -6, SPIKE, minutes=10, result="defeat"),
        battle(2, "brawlBall", 15099999, NO_PREVIEW, 6, COLT, minutes=10, result="victory"),
        battle(3, "brawlBall", None, None, 2, COLT, minutes=10),
        battle(1, "gemGrab", 15000002, "Mine", 7, COLT, minutes=20, kind="soloRanked"),
    ])
    save_battles(archive_path, "#OTHER", [battle(1, "heist", 15000011, "Braquage", 8, COLT)])


def test_modes_group_all_showdown_formats_and_count_only_distinct_played_maps(client_factory, played_modes):
    client, requests = client_factory()
    response = client.get("/modes")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert [(row.key, row.name, row.entries, row.map_count) for row in response.context["report"].mode_rows] == [
        ("showdown", "Survivant", 5, 2),
        ("brawlBall", "Brawlball", 3, 2),
    ]

    showdown = client.get("/modes/showdown").context["report"]
    assert (showdown.totals.entries, showdown.totals.net_trophies) == (5, 21)
    assert showdown.totals.results.winrate is None
    assert [(row.name, row.totals.entries, row.map_ids) for row in showdown.maps] == [
        ("Skull Creek", 4, (15000944, 15000945, 15000946)),
        ("Double Trouble", 1, (15000004,)),
    ]
    assert client.get("/modes/heist").status_code == 404
    assert requests == []


def test_homonymous_maps_use_separate_totals_brawlers_and_previews(client_factory, played_modes):
    client, requests = client_factory()
    params = {"map": "Skull Creek"}
    showdown = client.get("/modes/showdown/carte", params=params)
    brawl_ball = client.get("/modes/brawlBall/carte", params=params)
    assert showdown.status_code == brawl_ball.status_code == 200
    showdown_report, ball_report = (page.context["report"] for page in (showdown, brawl_ball))
    assert (showdown_report.totals.entries, showdown_report.totals.net_trophies) == (4, 19)
    assert {row.name for row in showdown_report.comparison} == {"Corbac", "Colt"}
    assert (ball_report.totals.entries, ball_report.totals.net_trophies, ball_report.totals.results.winrate) == (1, -6, 0)
    assert [row.name for row in ball_report.comparison] == ["Spike"]
    assert showdown.context["map_preview"].image == 15000944
    assert brawl_ball.context["map_preview"].image == 15000132
    assert client.get("/modes/brawlBall/carte", params={"map": "Double Trouble"}).status_code == 404
    assert requests == []


def test_mode_filters_scope_the_totals_map_rows_and_placements(client_factory, played_modes):
    client, requests = client_factory()
    params = {"period": "7", "brawler": str(COLT["id"]), "format": "duo"}
    mode = client.get("/modes/showdown", params=params).context["report"]
    card = client.get("/modes/showdown/carte", params={**params, "map": "Skull Creek"})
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
    legacy = client.get("/cartes", params=params)
    assert legacy.status_code == 200
    report = legacy.context["report"]
    assert (report.selected_map, report.totals.entries, report.totals.net_trophies) == ("Skull Creek", 1, 4)
    assert legacy.context["map_preview"].image == 15000945
    assert client.get("/cartes/apercu/15000945.webp").headers["content-type"] == "image/webp"
    assert requests == []
