"""Même journal brut pour les taux, les historiques et les deux sources des PNG."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from test_account_pages import _enter, _reply, _set_primary

from app.battle_archive import read_archive, save_battles
from app.battle_stats import BattleResults, battle_outcome
from app.dashboard import Dashboard
from app.play_sessions import KEY, report
from app.presentation import present_battles
from app.trophy_map_stats import TrophyMapFilters, read_mode_index, read_trophy_map_report
from app.weekly import monday, recap

TAG = "#MATHIS"
START = datetime(2025, 6, 4, 12, tzinfo=timezone.utc)
EXPECTED = BattleResults(2, 1, 1, 1)


@pytest.mark.parametrize("mode,rank,expected", [
    ("soloShowdown", 1, "victory"),
    ("soloShowdown", 2, "victory"),
    ("soloShowdown", 3, "victory"),
    ("soloShowdown", 4, "victory"),
    ("soloShowdown", 5, "draw"),
    ("soloShowdown", 6, "defeat"),
    ("soloShowdown", 7, "defeat"),
    ("soloShowdown", 8, "defeat"),
    ("soloShowdown", 9, "defeat"),
    ("soloShowdown", 10, "defeat"),
    ("duoShowdown", 1, "victory"),
    ("duoShowdown", 2, "victory"),
    ("duoShowdown", 3, "draw"),
    ("duoShowdown", 4, "defeat"),
    ("duoShowdown", 5, "defeat"),
    ("trioShowdown", 1, "victory"),
    ("trioShowdown", 2, "victory"),
    ("trioShowdown", 3, "draw"),
    ("trioShowdown", 4, "defeat"),
])
def test_each_place(mode, rank, expected):
    battle = {"mode": mode, "rank": rank}
    assert battle_outcome(battle) == expected
    battle.update(result="defeat" if expected == "victory" else "victory", trophyChange=8)
    assert battle_outcome(battle) == expected


@pytest.mark.parametrize("mode,overflow", [("soloShowdown", 11), ("duoShowdown", 6), ("trioShowdown", 5)])
def test_invalid_placement_never_falls_back_to_result_trophies_or_participant(mode, overflow):
    battle = dict(result="victory", trophyChange=9, players=[dict(tag=TAG, rank=1)])
    event = {"mode": mode}
    assert battle_outcome(battle, event) == "unknown"
    for rank in [None, False, True, 0, -1, 1.0, 1.5, "1", {}, [], overflow]:
        battle["rank"] = rank
        assert battle_outcome(battle, event) == "unknown"
        row, = present_battles([dict(battle=battle, event=event)], TAG)
        assert row["result_kind"] == "unknown" and "place" not in row["result"]


@pytest.mark.parametrize("mode", ["showdown", "brawlBall", "duels", "other"])
def test_no_format_inferred_from_rank(mode):
    battle = dict(mode=mode, type="teamRanked", rank=1, trophyChange=9)
    assert battle_outcome(battle) == "unknown"
    for result in ("victory", "defeat", "draw"):
        battle["result"] = f" {result} "
        assert battle_outcome(battle) == result
        row, = present_battles([dict(battle=battle)], TAG, show_rank=False)
        assert row["result_kind"] == result


def games(start=START, tag=TAG, brawler=None):
    # Le format peut venir de battle, de event, ou des deux.
    for minute, (mode, event, rank) in enumerate([
        ("soloShowdown", "showdown", 4), ("showdown", "duoShowdown", 2),
        (None, "trioShowdown", 3), ("trioShowdown", None, 4), ("duoShowdown", "duoShowdown", None),
    ]):
        battle = dict(type="ranked", trophyChange=8)
        if mode:
            battle["mode"] = mode
        if rank:
            battle["rank"] = rank
        player = dict(tag=tag, brawler=brawler or dict(id=16000001, name="COLT"))
        if mode == "soloShowdown":
            battle["players"] = [player]
        else:
            battle["teams"] = [[player, dict(tag="#8JADE", name="Jade")]]
        yield dict(battleTime=(start + timedelta(minutes=minute)).isoformat(),
                   event=dict(mode=event, map="Creek", id=15000944), battle=battle)


def test_old_payloads_recomputed_across_views_without_writes(archive_path):
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("""CREATE TABLE battles (player_tag TEXT, battle_key TEXT, battle_time TEXT,
                   payload TEXT, PRIMARY KEY (player_tag, battle_key))""")
        for game in games():
            stamp = datetime.fromisoformat(game["battleTime"]).isoformat(timespec="microseconds")
            db.execute("INSERT INTO battles VALUES (?,?,?,?)", (TAG, "time:" + stamp, stamp, json.dumps(game)))
    before = archive_path.read_bytes()
    now = START + timedelta(days=1)
    for compact in (False, True):
        board = Dashboard(compact=compact)
        picks = board.read(archive_path, TAG, {16000001: "COLT"}, window=(now - timedelta(days=7), now))
        assert board.results == picks[16000001] == EXPECTED
        assert board.results.winrate == pytest.approx(200/3)
    mode, = read_mode_index(archive_path, TAG).mode_rows
    maps = read_trophy_map_report(archive_path, TAG, TrophyMapFilters(map_name="Creek"))
    assert mode.results == maps.totals.results == maps.maps[0].totals.results == EXPECTED
    assert maps.comparison[0].totals.results == EXPECTED
    week = recap(archive_path, TAG, "trophees", monday(START), now)
    assert week["totals"] == week["pick"].totals == week["modes"][0].totals == EXPECTED
    assert week["streak"] == 2
    data = report(archive_path, TAG, now=now)
    assert data["sessions"][0]["results"] == data["trends"]["total"] == EXPECTED
    _, items = read_archive(archive_path, TAG)
    history = present_battles(items, TAG)
    assert [row["result_kind"] for row in history] == ["unknown", "defeat", "draw", "victory", "victory"]
    assert history[2]["result"] == "Égalité · 3e place"
    assert archive_path.read_bytes() == before


def test_mixed_session_comparison_teammates_and_png_inputs(client_factory, archive_path):
    client, calls = client_factory(_reply)
    _enter(client, "Orion")
    _set_primary(client, "/joueurs/MATHIS")
    before = len(calls)
    later = START + timedelta(hours=1)
    save_battles(archive_path, TAG, [
        *games(),
        dict(battleTime=(START + timedelta(minutes=6)).isoformat(),
             battle=dict(type="soloRanked", mode="heist", result="draw", rank=1)),
        dict(battleTime=later.isoformat(), battle=dict(type="ranked", mode="soloShowdown", rank=10, trophyChange=5)),
    ])
    url = "/sessions-jeu/" + START.strftime(KEY)
    page = client.get(url, params={"compare": later.strftime(KEY)})
    first, second = page.context["details"]
    assert first["kind"] == "mixed" and first["results"] == BattleResults(2, 1, 2, 1)
    assert second["results"] == BattleResults(0, 1, 0, 0)
    assert "66,7 %" in page.text and "0 %" in page.text
    for label in ("Brawlers", "Cartes"):
        assert first["tables"][label][0][1] == EXPECTED
    assert first["tables"]["Coéquipiers"] == [("Jade · #8JADE", BattleResults(1, 1, 1, 1))]
    summary = client.get(url + "/resume").json()
    assert [summary[k] for k in ("wins", "losses", "draws", "unknown")] == [2, 1, 2, 1]
    assert summary["line"] == [1, 2, 2, 1, 1, 1]
    weekly = client.get("/recaps", params={"tag": "MATHIS", "semaine": str(monday(START))})
    assert weekly.context["totals"] == BattleResults(2, 2, 1, 1)
    assert 'data-rate="50,0 %" data-decisive="4"' in weekly.text
    assert len(calls) == before


def test_player_and_brawler_pages_share_recent_results(client_factory, profile):
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    items = list(games(start, profile["tag"], profile["brawlers"][0]))

    def reply(request):
        return httpx.Response(200, json={"items": items} if request.url.path.endswith("battlelog") else profile)

    client, calls = client_factory(reply)
    dashboard = client.get("/local/tableau-de-bord")
    player = client.get("/joueurs/2ABC123")
    brawler = client.get("/local/brawlers/16000000")
    assert dashboard.context["board"].results == player.context["overview"].results == EXPECTED
    assert brawler.context["recent"] == EXPECTED
    for page in (dashboard, player, brawler):
        assert "66,7 %" in page.text and "Défaite · 4e place" in page.text
    assert "Bilan · <b>2 V</b> · 1 D" in dashboard.text
    assert len(calls) == 2
