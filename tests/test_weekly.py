import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.account_prestige_trophies import CREATE_PRESTIGE_POINTS
from app.battle_archive import save_battles
from app.clubs import snapshot
from app.ranked_history import save_ranked_profile
from app.sqlite_backup import CLUB_SCHEMA
from app.trophy_history import SCHEMA
from app.weekly import PRESTIGE, WEEK, bounds, monday, recap

TAG = "#2ABC123"
DAY = date(2025, 12, 29)
START, END = bounds(DAY)


def game(t, kind="ranked", result="victory", name="Nova"):
    return dict(battleTime=t.isoformat(), event=dict(id=15000001, map="Stade étoilé", mode="brawlBall"),
                battle=dict(type=kind, result=result, trophyChange=8 if result == "victory" else -4,
                            teams=[[dict(tag=TAG, name=name, brawler=dict(id=16000000, name="SHELLY")),
                                    dict(tag="#Y22", name="Luna")]]))


def test_calendar():
    for day, hours in [(date(2025, 3, 24), 167), (date(2025, 10, 20), 169), (DAY, 168)]:
        start, end = bounds(day)
        assert end-start == timedelta(hours=hours)
        assert monday(start) == monday(end-timedelta(microseconds=1)) == day
        assert monday(end) == day+WEEK
    assert END.year == 2026


def test_results(archive_path):
    games = [game(START + timedelta(minutes=i)) for i in range(4)]
    unknown = game(START + timedelta(hours=1), result=None)
    unknown["battle"].update(mode="soloShowdown")
    unknown["event"]["mode"] = "soloShowdown"
    save_battles(archive_path, TAG, games + [unknown, game(END), game(START-timedelta(seconds=1))])
    data = recap(archive_path, TAG, "trophees", DAY, END)
    assert data["totals"].total == 5 and data["totals"].unknown == 1
    assert data["champion"] is None and data["streak"] == 4
    assert recap(archive_path, TAG, "trophees", DAY, END, 4)["champion"]
    save_battles(archive_path, TAG, [game(END-timedelta(seconds=1), result="defeat")])
    data = recap(archive_path, TAG, "trophees", DAY, END)
    assert data["champion"].totals.winrate == 80
    assert data["gain"].endswith("+24")
    assert not recap(archive_path, TAG, "classe", DAY, END)["available"]


def test_ranked(archive_path):
    save_ranked_profile(archive_path, TAG, dict(rankedRankName="Or"), START)
    assert recap(archive_path, TAG, "classe", DAY, END)["curve"]["last"] is None
    for i, elo in enumerate([5300, 1000]):
        save_ranked_profile(archive_path, TAG, dict(rankedSeasonId=i, rankedElo=elo), START+timedelta(days=i+1))
    save_battles(archive_path, TAG, [game(START+timedelta(minutes=i), "teamRanked", r)
                                     for i, r in enumerate(["victory"]*4+["draw", None])])
    data = recap(archive_path, TAG, "classe", DAY, END)
    assert data["reset"] and data["curve"]["delta"] is None and data["curve"]["lines"] == []
    assert data["ally"] is None and data["totals"].winrate == 100
    assert data["totals"].unknown == data["totals"].draws == 1
    assert data["partner"].name == "Luna"
    save_battles(archive_path, TAG, [game(START+timedelta(hours=1), "soloRanked")])
    assert recap(archive_path, TAG, "classe", DAY, END)["ally"].tag == "#Y22"


def test_compacted(archive_path):
    for t in (START-timedelta(minutes=1), START+timedelta(minutes=1)):
        save_ranked_profile(archive_path, TAG, dict(rankedElo=890), t)
    for day in (DAY-WEEK, DAY):
        curve = recap(archive_path, TAG, "classe", day, END)["curve"]
        assert curve["first"] == 890 and curve["delta"] is None


def seed(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(SCHEMA[0])
        db.execute(CREATE_PRESTIGE_POINTS)
        db.execute(CLUB_SCHEMA["club_snapshots"])
        for i, change in enumerate((0, 76, 51, 125, 179, 148, 236, 284)):
            t = START + timedelta(hours=23*i+1)
            stamp = t.isoformat(timespec="microseconds")
            db.execute("INSERT INTO account_trophy_points VALUES(NULL,?,?,?)", (TAG, stamp, 41000+change))
            db.execute(f"INSERT INTO {PRESTIGE} VALUES(?,?,?)", (TAG, stamp, 200-i))
            members = [dict(tag=k, name=n, role="member", trophies=41000+change-j*12*i)
                       for j, (k,n) in enumerate([(TAG,"Nova"),("#YYY","Léo"),("#ZZZ","Lou"),
                                                  ("#OLD" if not i else "#NEW","Max")])]
            snapshot(db, dict(tag="#BPP", name="Étoile Nord", members=members, badgeId=8,
                              trophies=sum(m["trophies"] for m in members)), t)
    for i, elo in enumerate([6880, 7060, 6950, 7100, 7230, 7160, 7280, 7320]):
        save_ranked_profile(path, TAG, dict(rankedRankName="Mythique III", rankedElo=elo),
                            START+timedelta(hours=23*i+1))
    save_battles(path, TAG, [game(START+timedelta(hours=i), "soloRanked" if i%2 else "ranked",
                                  "defeat" if i%3==0 else "victory") for i in range(48)])


def test_collective_and_progress(archive_path):
    seed(archive_path)
    data = recap(archive_path, "#BPP", "club", DAY, END)
    assert data["tracked"] == data["active"] == data["joined"] == data["left"] == 1
    assert data["curve"]["delta"] == data["shared"] + data["composition"]
    assert len(data["leaders"]) == 3 and data["collective"]
    assert data["totals"].total == 24
    data = recap(archive_path, TAG, "trophees", DAY, END)
    assert data["curve"]["delta"] == 284 and data["prestige"]["delta"] == -7
    assert data["curve"]["span"].startswith("29/12")
    assert recap(archive_path, TAG, "classe", DAY, END)["curve"]["delta"] == 440


def test_public(client_factory, archive_path):
    client, calls = client_factory()
    current = monday(datetime.now(timezone.utc))
    assert client.get("/recaps?tag=ABC").context["day"] == current-WEEK
    assert "Provisoire" in client.get(f"/recaps?tag=ABC&semaine={current}").text
    for query in ("tag=x!", "semaine=2025-12-30", "semaine=2099-01-05", "type_bilan=secret"):
        assert client.get("/recaps?"+query).status_code == 422
    save_battles(archive_path, TAG, [game(START, name="<script>")])
    page = client.get("/recaps?tag=2abc123&semaine=2025-12-29&email=private@example.org")
    assert page.status_code == 200 and "private@example.org" not in page.text
    assert "&lt;script&gt;" in page.text and 'data-avatar=""' in page.text
    assert page.context["link"] == "/recaps?tag=2ABC123&type_bilan=trophees&semaine=2025-12-29"
    assert not calls


def test_pages(client_factory, archive_path):
    client, calls = client_factory()
    seed(archive_path)
    for kind in ("trophees", "classe", "club"):
        tag = "BPP" if kind == "club" else TAG[1:]
        page = client.get(f"/recaps?tag={tag}&type_bilan={kind}&semaine={DAY}")
        assert page.status_code == 200 and "Télécharger en PNG" in page.text
        assert "1080" in page.text and "no-store" in page.headers["cache-control"]
        if os.getenv("WEEKLY_PREVIEW"):
            Path(".pytest_cache", kind+".html").write_text(page.text, encoding="utf-8")
    assert not calls


def test_empty_and_quiet(client_factory, archive_path, monkeypatch):
    client, calls = client_factory()
    url = "/recaps?tag=2ABC123&type_bilan=classe&semaine=2025-12-29"
    assert "Aucune donnée collectée" in client.get(url).text
    save_ranked_profile(archive_path, TAG, dict(rankedElo=0), START)
    monkeypatch.setenv("BRAWL_RECAP_MIN_GAMES", "8")
    page = client.get(url)
    assert "Aucune activité classée" in page.text and page.context["minimum"] == 8
    assert page.context["curve"]["delta"] is None and page.context["curve"]["first"] == 0
    assert not calls


def test_separate_accounts(client_factory, archive_path):
    from app import accounts
    client, calls = client_factory()
    token = accounts.create_account(archive_path, "Confidentiel", "Un-mot-de-passe-de-test-36")
    accounts.set_favorite(archive_path, token, "#PRIVATE", name="Favori privé")
    seed(archive_path)
    for tag, kind in [("BPP", "club"), ("2ABC123", "classe")]:
        page = client.get(f"/recaps?tag={tag}&type_bilan={kind}&semaine={DAY}")
        assert page.status_code == 200
        assert all(value not in page.text for value in (token, "Confidentiel", "Favori privé", "#PRIVATE"))
    assert not calls


def test_partial_results_and_survivor(client_factory, archive_path):
    games = []
    for i, outcome in enumerate(["victory"]*24 + ["defeat"]*13 + ["draw"] + [None]*152):
        item = game(START + timedelta(minutes=i), result=outcome)
        if outcome is None:
            item["event"]["mode"] = "soloShowdown"
            if i == 38:
                item["battle"]["rank"] = 1
        games.append(item)
    save_battles(archive_path, TAG, games)
    client, calls = client_factory()
    page = client.get(f"/recaps?tag=2ABC123&semaine={DAY}")
    assert "39 sur 190" in page.text and "38 sur 190" in page.text
    assert 'data-rate="65,8 %" data-decisive="38"' in page.text and 'data-middle="—"' in page.text
    assert page.context["totals"].unknown == 151 and not calls
