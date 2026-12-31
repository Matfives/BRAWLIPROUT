"""Daily Rush sur une archive fictive, y compris les écrans de recette."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import accounts, daily
from app.battle_archive import save_battles
from app.clubs import change, snapshot
from app.daily import calendar_day
from app.dashboard import read_day
from app.play_sessions import report as sessions
from app.ranked_history import save_ranked_profile
from app.trophy_history import SCHEMA
from test_account_pages import COLT, PASSWORD, _enter, _reply, _set_primary
from test_clubs import sample

UTC = timezone.utc
NOW = datetime(2026, 10, 26, 13, tzinfo=UTC)
TAG = "#MATHIS"
DAY = calendar_day("yesterday", now=NOW)
HOUR = timedelta(hours=1)
TICK = timedelta(microseconds=1)


@pytest.mark.parametrize("month,date,hours", [(3, 30, 23), (10, 26, 25), (12, 31, 24)])
def test_paris_midnights(month, date, hours):
    now = datetime(2026, month, date, 9, tzinfo=UTC)
    yesterday = calendar_day("yesterday", now=now)
    today = calendar_day("today", "../invalid", now)
    assert yesterday.zone.key == today.zone.key == "Europe/Paris"
    assert yesterday.end + TICK == today.start == yesterday.start + hours * HOUR
    assert today.end == now and today.start.astimezone(today.zone).hour == 0
    assert calendar_day("today", now=yesterday.start).next_midnight == today.start
    assert calendar_day("today", "America/New_York", now).start != today.start
    assert calendar_day("today", "Asia/Kathmandu", now).start.minute == 15
    assert calendar_day("today", "No/Such", now).zone.key == "Europe/Paris"


def battle(at, outcome="victory", ranked=False):
    data = dict(mode="brawlBall", type="soloRanked" if ranked else "ranked", result=outcome,
                teams=[[dict(tag=TAG, brawler=dict(id=COLT, name="COLT"))]])
    if not ranked:
        data["trophyChange"] = 8 if outcome == "victory" else -5
    return dict(battleTime=at.isoformat(), event=dict(mode="brawlBall", map="Stade"), battle=data)


def profiles(path, tag, values):
    for hour, elo, season in values:
        save_ranked_profile(path, tag, dict(rankedRankName="Masters", rankedElo=elo, rankedSeasonId=season),
                            DAY.start + hour * HOUR)


def points(db, tag, values, hero=None):
    for hour, value in values:
        stamp = (DAY.start + hour * HOUR).isoformat(timespec="microseconds")
        if hero:
            db.execute("INSERT INTO brawler_trophy_points VALUES(NULL,?,?,?,?,?,?)",
                       (tag, *hero, stamp, value, 0))
        else:
            db.execute("INSERT INTO account_trophy_points VALUES(NULL,?,?,?)", (tag, stamp, value))


def test_exact_bounds_and_missing(archive_path):
    empty = read_day(archive_path, TAG, DAY, overview=True)
    assert empty["rank"].delta is empty["history"].variation.delta is empty["results"].winrate is None
    assert not archive_path.exists()
    save_battles(archive_path, TAG, [battle(DAY.start - TICK), battle(DAY.start, "defeat"),
        battle(DAY.end, "draw"), battle(DAY.end + TICK), battle(DAY.start + HOUR, "unknown")])
    profiles(archive_path, TAG, [(3, 7100, 3), (4, 7100, 3), (25, 8000, 3)])
    with closing(sqlite3.connect(archive_path)) as db, db:
        for stmt in SCHEMA:
            db.execute(stmt)
        points(db, TAG, [(-1, 200), (2, 180), (25, 400)])
        points(db, TAG, [(-1, 100), (1, 110), (24, 100), (25, 300)], (COLT, "COLT"))
    data = read_day(archive_path, TAG, DAY, overview=True)
    assert data["history"].variation.delta == -20
    assert data["progress"][0]["progress"].delta == 0
    assert data["rank"].delta == 0 and len(data["rank"].points) == 2
    assert data["results"].total == 3 and data["results"].winrate == 0
    assert data["results"].draws == data["results"].unknown == 1
    # Deux sessions à cheval sur minuit. Seule celle finissant hier appartient à hier.
    assert sessions(archive_path, TAG, day=DAY, now=NOW)["trends"]["count"] == 2


@pytest.mark.parametrize("values", [[(1, 6000, 1)], [(1, 7000, 1), (2, 5000, 2)],
    [(1, 7000, None), (2, 5000, None)], [(1, 0, 1), (2, None, 1), (3, 90, 1)]])
def test_unusable_elo_and_lone_reading(archive_path, values):
    profiles(archive_path, TAG, values)
    with closing(sqlite3.connect(archive_path)) as db, db:
        for stmt in SCHEMA:
            db.execute(stmt)
        points(db, TAG, [(-5, 800)])
        points(db, TAG, [(1, 20)], (COLT, "COLT"))
    data = read_day(archive_path, TAG, DAY, overview=True)
    assert data["rank"].delta is data["history"].variation.delta is None
    assert not data["history"].points and data["progress"][0]["progress"].delta is None


@pytest.fixture
def fixed_day(monkeypatch):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)
    monkeypatch.setattr(daily, "datetime", Fixed)


def capture(name, response):
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    if directory := os.getenv("RUSH_OUT"):
        target = Path(directory)
        target.mkdir(exist_ok=True, parents=True)
        (target / (name + ".html")).write_bytes(response.content)


def test_scopes_and_views(client_factory, archive_path, fixed_day, monkeypatch):
    client, calls = client_factory(_reply)
    url = "/tableau-de-bord?period=yesterday"
    assert client.get(url, follow_redirects=False).status_code == 303
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    assert client.get("/local" + url).status_code == 404
    assert client.get("/sessions-jeu?days=today", follow_redirects=False).status_code == 303
    _enter(client, "Orion")
    _set_primary(client, "/joueurs/MATHIS")
    calls.clear()
    with closing(sqlite3.connect(archive_path)) as db, db:
        values = [(0, 41000), (2, 41016), (3, 41011), (7, 41035), (9, 41025),
                  (11, 41041), (14, 41057), (17, 41052), (19, 41076), (21, 41084)]
        points(db, TAG, values)
        points(db, TAG, [(0, 630), (2, 646), (3, 641), (14, 657), (21, 681)], (COLT, "COLT"))
        points(db, TAG, [(7, 562), (18, 600)], (16000000, "SHELLY"))
        points(db, TAG, [(9, 480), (17, 475)], (16000009, "DYNAMIKE"))
        points(db, "#OTHER", [(1, 999999), (5, 1)])
    profiles(archive_path, TAG, [(2, 7510, 7), (3, 7500, 7), (15, 7520, 7), (21, 7475, 7)])
    save_battles(archive_path, TAG, [battle(DAY.start + i*HOUR, "victory" if i % 3 else "defeat", i > 14)
                                     for i in range(1, 22)])
    page = client.get(url + "&player_tag=OTHER")
    capture("bord", page)
    assert page.context["history"].variation.delta == 84 and page.context["rank"].delta == -35
    assert page.context["results"].total == 21 and page.context["results"].winrate == pytest.approx(66.7, abs=.05)
    assert "02:00 CEST" in page.text and "02:00 CET" in page.text
    for name, path in [("classe", "/ranked"), ("compte", "/trophees"), ("modes", "/modes"),
                       ("cartes", "/cartes"), ("brawler", f"/brawlers/{COLT}"),
                       ("public", f"/joueurs/MATHIS/brawlers/{COLT}")]:
        page = client.get(path + "?period=yesterday&tz=Europe%2FParis")
        capture(name, page)
        assert "Hier" in page.text and "Aujourd’hui" in page.text
        if name == "classe":
            assert page.context["report"].totals.total == 7 and page.context["report"].history.delta == -35
        if name == "cartes":
            assert page.context["report"].totals.entries == 14
        if name == "brawler":
            assert page.context["history"].progress.delta == 51 and page.context["trophy_battle_count"] == 14
    assert client.get("/trophees?series=prestige&period=yesterday").status_code == 200
    assert client.get("/modes/brawlBall?period=today").status_code == 200
    assert client.get("/tableau-de-bord?period=today&refresh=1").status_code == 200
    assert client.get("/sessions-jeu?days=yesterday").context["trends"]["count"] == 21
    assert client.get("/ranked?period=yesterday&tz=America/New_York").context["rush_day"].zone.key == "America/New_York"
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", TAG)
    for path in ("/trophees", "/ranked", f"/brawlers/{COLT}"):
        assert client.get("/joueurs/MATHIS" + path + "?period=today").status_code == 404
    assert "Daily Rush" not in client.get(url).text
    assert not calls


def test_today_no_future_or_interpolation(archive_path):
    day = calendar_day("today", "America/New_York", NOW)
    save_battles(archive_path, TAG, [battle(day.start), battle(NOW), battle(NOW + TICK)])
    for at in (day.start - TICK, NOW + TICK):
        save_ranked_profile(archive_path, TAG, dict(rankedSeasonId=3, rankedElo=6000), at)
    data = read_day(archive_path, TAG, day, overview=True)
    assert not data["rank"].points and data["rank"].delta is None
    assert data["results"].total == 2 and data["results"].winrate == 100


def test_daily_club(client_factory, archive_path, fixed_day, monkeypatch):
    client, calls = client_factory()
    assert "Aucun relevé" in client.get("/clubs/ABC?days=today").text
    first, last = sample(7), sample(7)
    for i, name in enumerate(("Nova", "Jade", "Aurore", "Mistral", "Sol", "Nox", "Retrait")):
        tag = f"#ABC{i}"
        first["members"][i]["name"] = last["members"][i]["name"] = name
        last["members"][i]["trophies"] += [10, 60, 0, -20, 0, 700, 800][i]
        if i < 5:
            token = accounts.create_account(archive_path, "Rush" + str(i), PASSWORD)
            assert accounts.save_primary_profile(archive_path, token, tag, name)
            profiles(archive_path, tag, [(3, 7500, 4), (19, [7590, 7490, 7500, 7800, 6000][i], 5 if i==4 else 4)])
    change(archive_path, token, "#ABC", "favorite", (first, NOW))
    first["members"].pop(4)
    for club in (first, last):
        club["trophies"] = sum(m["trophies"] for m in club["members"])
    with closing(sqlite3.connect(archive_path)) as db, db:
        for stmt in SCHEMA:
            db.execute(stmt)
        snapshot(db, first, DAY.start + HOUR)
        snapshot(db, last, DAY.start + 22*HOUR)
        points(db, "#ABC0", [(0, 920), (21, 1010), (25, 10)])
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#ABC6")
    page = client.get("/clubs/ABC?days=yesterday")
    capture("club", page)
    assert "Retrait" not in page.text and "ABC6" not in page.text
    assert [r["delta"] for r in page.context["rush"]["delta"]] == [90, 60, 0, -20]
    assert [r["elo_delta"] for r in page.context["rush"]["elo_delta"]] == [300, 90, 0, -10]
    assert not calls
