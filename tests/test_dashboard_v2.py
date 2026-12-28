"""Les cartes partagent les mêmes bornes et la même archive que le palmarès."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from app import dashboard, main
from app.account_prestige_trophies import save_account_prestige_trophies
from app.battle_archive import save_battles
from app.battle_stats import BattleResults
from app.dashboard import DAY, Dashboard, chart_series
from app.ranked_history import save_ranked_profile
from app.trophy_history import SCHEMA, TrophyPoint
from app.weekly_brawler_gains import read_weekly_brawler_gains

NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
TAG = "#2ABC123"


def game(age, result=None, kind="ranked", mode="bounty"):
    battle = dict(type=kind, mode=mode, trophyChange=8,
                  players=[dict(tag=TAG, brawler={"id": 16000001, "name": "COLT"})])
    if result:
        battle["result"] = result
    else:
        battle["rank"] = 1
    return dict(battleTime=(NOW-age).isoformat(), battle=battle, event={"mode": mode})


def read(path):
    board = Dashboard()
    gains = read_weekly_brawler_gains(path, TAG, now=NOW, results_reader=board.read)
    return board, gains


def test_decisive_coverage_and_periods_are_scoped(archive_path):
    save_battles(archive_path, TAG, [
        game(DAY, "victory"), game(DAY*2, "draw"), game(DAY*3, mode="soloShowdown"),
        game(DAY*4, "defeat", "teamRanked"), game(DAY*7, "victory", "soloRanked"),
        game(DAY*8, "defeat"), game(DAY*14, "defeat"), game(DAY*29, "victory"),
        game(DAY*31, "victory"), game(-DAY, "victory"),
    ])
    save_battles(archive_path, "#OTHER", [game(DAY, "victory")])
    board, _ = read(archive_path)
    assert board.results == BattleResults(3, 1, 1, 0)
    assert board.results.winrate == 75
    assert board.previous == BattleResults(0, 2, 0, 0)
    assert board.games_delta == 3 and board.rate_delta == 75
    assert board.games == [1, None, None, 1, 1, 1, 1]
    assert board.rates[-3:] == [100, None, 100]
    assert board.modes["classe", 7][0]["results"] == BattleResults(1, 1, 0, 0)
    by_mode = {row["key"]: row["results"] for row in board.modes["trophees", 7]}
    assert by_mode["showdown"].winrate == 100
    assert by_mode["bounty"] == BattleResults(1, 0, 1, 0)
    assert board.modes["trophees", 30][0]["results"] == BattleResults(2, 2, 1, 0)


def test_absences_do_not_create_values_or_files(archive_path):
    board, _ = read(archive_path)
    assert not archive_path.exists()
    assert board.results.winrate is board.games_delta is board.rate_delta is None
    assert board.rank.elo is None and not board.charts[90]["points"]
    missing = game(DAY, mode="duoShowdown")
    del missing["battle"]["rank"]
    save_battles(archive_path, TAG, [missing, game(2*DAY, "draw")])
    board, _ = read(archive_path)
    assert board.results.total == 2 and board.results.decisive == 0
    assert board.rate_delta is None and board.games_delta is None
    assert all(value is None for value in board.rates)


def test_readings_at_real_dates_preserve_gaps_and_first_endpoint(archive_path):
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute(SCHEMA[0])
        for offset, n in [(91, 1), (64, 500), (30, 600), (29, 650), (6, 700), (-1, 800)]:
            db.execute("INSERT INTO account_trophy_points(player_tag,recorded_at,trophies) VALUES(?,?,?)",
                       (TAG, (NOW-offset*DAY).isoformat(timespec="microseconds"), n))
    board, _ = read(archive_path)
    assert board.charts[90]["delta"] == 699 and board.charts[30]["delta"] == 100
    assert board.charts[7]["delta"] == 50
    assert "antérieure" in board.charts[7]["coverage"]
    assert [p[1] for p in board.charts[30]["points"]] == [600, 650, 700]
    assert board.charts[30]["points"][-1][3] - board.charts[30]["points"][-2][3] == 23
    points = [TrophyPoint(NOW-timedelta(hours=h), n) for h, n in [(3, 0), (2, 8), (1, 11)]]
    assert chart_series(points, NOW-DAY)["delta"] == 11
    assert len(chart_series(points, NOW-DAY)["points"]) == 2


def test_rank_without_elo_and_incomplete_prestige(archive_path):
    save_ranked_profile(archive_path, TAG, {"rankedRankName": "Diamond II"}, NOW-DAY)
    save_ranked_profile(archive_path, TAG, {"rankedRankName": "Diamond II"}, NOW-DAY+timedelta(hours=1))
    for day, prestige in [(6, 1), (4, None), (2, 2), (1, None)]:
        profile = {"brawlers": [{"id": 1, "trophies": 80, "prestigeLevel": prestige}]}
        save_account_prestige_trophies(archive_path, TAG, profile, recorded_at=NOW-day*DAY)
    board, _ = read(archive_path)
    assert board.rank_name == "Diamant II" and board.badge.endswith("/Diamond.png")
    assert board.rank.elo is None and board.rank.observed_at == NOW-DAY+timedelta(hours=1)
    assert [row[1] for row in board.prestige["points"]] == [80, None, 1080, None]
    assert board.prestige["delta"] is None


def test_brawler_gains_and_radar_share_one_battle_query(archive_path, monkeypatch):
    save_battles(archive_path, TAG, [game(DAY, "victory")])
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute(SCHEMA[2])
        for days, trophies in [(8, 201), (1, 231)]:
            db.execute("""INSERT INTO brawler_trophy_points
                (player_tag,brawler_id,brawler_name,recorded_at,trophies,prestige) VALUES(?,?,?,?,?,?)""",
                (TAG, 16000001, "COLT", (NOW-days*DAY).isoformat(), trophies, 0))
    queries = []
    original = dashboard.open_read_only

    def trace(path):
        connection = original(path)
        connection.set_trace_callback(queries.append)
        return connection

    monkeypatch.setattr(dashboard, "open_read_only", trace)
    board, gains = read(archive_path)
    assert gains.rows[0].variation.delta == 30
    assert gains.rows[0].results == board.results == BattleResults(1, 0, 0, 0)
    assert sum("FROM battles" in sql for sql in queries) == 1


def test_v2_actual_profile_and_return_to_original(client_factory, profile, monkeypatch):
    profile.update(rankedRankName="Masters I", rankedElo=0, club={}, icon={"id": 28000014})
    client, calls = client_factory()
    welcome = client.get("/")
    assert 'href="/inscription"' in welcome.text and "Rechercher un club" in welcome.text and not calls
    page = client.get("/local/tableau-de-bord")
    assert 'class="db-layout"' in page.text and "Maîtres I" in page.text and "0 ELO" in page.text
    assert "Sans club" in page.text and "28000014.png" in page.text
    assert page.context["prestige_trophies"] == 800
    assert 'data-days="90"' in page.text and "db-mode-table" in page.text
    assert len(calls) == 2
    monkeypatch.setitem(main.templates.env.globals, "ux_v2", False)
    old = client.get("/local/tableau-de-bord")
    assert "Chaque partie" in old.text and "dashboard.js" not in old.text and "board" not in old.context
    assert "welcome.css" not in client.get("/").text and len(calls) == 2
