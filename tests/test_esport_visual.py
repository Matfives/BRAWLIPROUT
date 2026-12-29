import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.brawler_catalog import brawler_portrait_path
from app.esport_matches import Match
from app.esport_visual import composition, ranked
from app.sqlite_backup import open_read_only
from test_esport import login, post
from test_esport_analytics import A, B, T, UTC, coach, entry

C = "#CCC"
MATCH = Match(T, "trophy", "gemGrab", 15000007, "Hard Rock Mine", "victory", (A, B, C),
              ((A, 16000000), (B, 16000001), (C, 16000002)), 2)


def test_keys_and_incomplete_sides():
    swapped = replace(MATCH, picks=((A, 16000001), (B, 16000000), (C, 16000002)))
    assert composition(MATCH, "exact") != composition(swapped, "exact")
    assert composition(MATCH, "trio") == composition(swapped, "trio")
    assert composition(MATCH, "picks") == composition(swapped, "picks")
    assert composition(MATCH, "exact") == composition(replace(MATCH, picks=MATCH.picks[::-1]), "exact")
    assert not composition(replace(MATCH, mode="gemGrab5V5"), "trio")
    assert not composition(replace(MATCH, players=(A, B)), "exact")
    missing = replace(MATCH, picks=MATCH.picks[:2])
    assert composition(missing, "trio") and not composition(missing, "picks")


def test_rank_limits_and_uncertainty():
    loss = replace(MATCH, outcome="defeat")
    buckets = {1: [MATCH]*9, 2: [MATCH]*10, 3: [loss]*20, 4: [MATCH, loss]*30,
               5: [replace(MATCH, outcome="unknown")]*20, 6: [MATCH]*100}
    ranks = ranked(buckets, 5)
    assert [r["key"] for r in ranks["best"]] == [6, 2]
    assert [r["key"] for r in ranks["weak"]] == [3]
    assert len(ranks["frequent"]) == 5
    assert len(ranked({i: [MATCH]*20 for i in range(12)}, 5)["best"]) == 5


def test_entry_cookie_and_revocation(coach, archive_path):
    guest, owner, org, url, _ = coach
    assert guest.get("/esport/coach").url.path == "/esport"
    assert owner.get("/esport/coach").url.path == url
    second = post(owner, org, "create_roster", name="Réserve") + "/coach"
    page = owner.get(second)
    cookie = page.cookies["bst_coach"]
    assert "HttpOnly" in page.headers["set-cookie"] and org not in cookie
    assert owner.get("/esport/coach").url.path == second
    other = login(archive_path, "Assist")
    other.cookies.set("bst_coach", cookie)
    assert other.get("/esport/coach").url.path == "/esport/mes-organisations"
    post(owner, org, "invite", username="Assist")
    post(other, "/esport", "accept", invite=1)
    assert other.get("/esport/coach").url.path == url
    post(owner, org, "demote", account=other.session.account.id)
    assert other.get(url).status_code == 404
    assert other.get("/esport/coach").url.path == "/esport/mes-organisations"
    post(owner, org, "archive_roster", roster=2)
    assert owner.get("/esport/coach").url.path == url


def test_read_only_supervision_and_audit(coach, archive_path):
    guest, owner, org, url, calls = coach
    post(owner, org, "edit", name="Private", visibility="private")
    route = url.replace("/o/", "/supervision/")
    assert guest.get(route, follow_redirects=False).status_code == 303
    assert owner.get(route).status_code == 403
    admin = login(archive_path, "Global")
    set_admin(archive_path, "Global", enabled=True)
    assert admin.get(url).status_code == 404
    assert route in admin.get("/admin/esport/1").text
    assert admin.post(route).status_code == 405
    page = admin.get(route)
    assert page.status_code == 200 and "SUPERVISION EN LECTURE SEULE" in page.text
    assert "Gérer les membres" not in page.text and "bst_coach" not in page.cookies
    assert page.headers["cache-control"] == "no-store"
    with closing(open_read_only(archive_path)) as db:
        assert db.execute("SELECT actor_id,org_id,target_id FROM esport_audit WHERE event='admin_coach'").fetchall() == [
            (admin.session.account.id, 1, 1)]
    set_admin(archive_path, "Global", enabled=False)
    assert admin.get(route).status_code == 403 and not calls


def test_filters_history_and_shared_artwork(coach, archive_path, monkeypatch):
    _, owner, org, url, calls = coach
    post(owner, org, "add", tag=C, role="starter", roster=1)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("UPDATE esport_members SET joined_at=1")
    now = datetime.now(UTC)
    rows = []
    for i in range(30):
        row = entry(now-timedelta(minutes=i+1), outcome="victory" if i < 15 else "defeat")
        row["event"].update(id=15000007, map="Hard Rock Mine")
        if i >= 15:
            x, y, _ = row["battle"]["teams"][0]
            x["brawler"], y["brawler"] = y["brawler"], x["brawler"]
        rows.append(row)
    for tag in (A, B, C):
        save_battles(archive_path, tag, rows)
    save_battles(archive_path, A, [entry(now-timedelta(days=1), sides=[
        [A, "#OTHER", "#GUEST"], ["#FOO", "#BAR", "#BAZ"]])])
    page = owner.get(url)
    assert page.context["complete"] == 30
    assert page.context["people"][0]["personal"].total == 31
    assert page.context["history_page"]["pages"] == 3
    assert len(page.context["ranks"]["all"]) == 2
    assert len(owner.get(url+"?level=picks").context["ranks"]["all"]) == 1
    assert len(owner.get(url+"?level=trio").context["ranks"]["all"]) == 1
    assert brawler_portrait_path(16000000) in page.text
    assert "/cartes/apercu/15000007.webp" in page.text
    assert "mode-icons/gemGrab.webp" in page.text
    assert "#OTHER" not in page.text and "#DDD" not in page.text
    first = page.context["ranks"]["best"][0]
    link = page.context["link"]("historique", focus=first["code"])
    assert "AAA" not in link
    focused = owner.get(url + link).context
    assert focused["summary"]["total"].victories == 15
    assert focused["summary"]["total"].defeats == 0
    assert len(owner.get(url+"?games=3").context["history_page"]["rows"]) == 6
    assert owner.get(url+"?mode=heist").context["complete"] == 0
    assert owner.get(url+"?arena=15000007").context["complete"] == 30
    player_link = page.context["link"]("compos", player=page.context["people"][0]["code"])
    assert owner.get(url+player_link).context["member"] == A
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "AAA")
    assert owner.get(url+player_link).status_code == 422
    hidden = owner.get(url+link)
    assert A not in hidden.text and not hidden.context["history_page"]["rows"] and not calls


@pytest.mark.parametrize("query", ["level=all", "games=0", "player=AAA", "mode=bogus", "focus=!!!"])
def test_invalid_filters(coach, query):
    assert coach[1].get(coach[3]+"?"+query).status_code == 422
