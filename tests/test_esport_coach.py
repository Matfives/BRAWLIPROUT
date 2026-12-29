import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from threading import Barrier

import httpx
import pytest

from app import accounts, discord_data, main, play_sessions
from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.battle_stats import BattleResults
from app.collection import Collector
from app.collection_metrics import Cycle
from app.config import Settings
from app.esport_advice import recommend, target, wilson
from app.esport_analytics import _summary, continuity, report
from app.esport_history import Membership, role_changes
from app.esport_matches import Match
from app.sqlite_backup import (InvalidBackup, backup_database, open_read_only,
                               prepare_restored_database, verify_database)
from test_esport import login, post
from test_esport_analytics import A, B, T, UTC, coach, entry


def model(outcomes):
    matches = [Match(T-timedelta(minutes=i), "trophy", "gemGrab", 123, "Mine",
                     result, (A, B), ((A, 16000000),), 2) for i, result in enumerate(outcomes)]
    return _summary(matches, {A, B}, {A, B})


def test_intervals_and_links():
    assert wilson(BattleResults(0, 0, 2, 1)) == (0, 100)
    assert wilson(BattleResults(5, 5, 5, 1)) == pytest.approx((23.659, 76.341), abs=.001)
    assert target(6, 12) == "&detail=6&page=2#ligne-0"
    assert target(6, 23) == "&detail=6&page=2#ligne-11"


@pytest.mark.parametrize("size,level", [(0, "Insuffisante"), (9, "Insuffisante"), (10, "Exploratoire"),
                                         (29, "Exploratoire"), (30, "Modérée"), (100, "Bonne")])
def test_prudence(size, level):
    summary = model(["victory"] * size + ["draw"] * 3)
    cards = recommend(summary, "7 jours", [])
    assert cards == recommend(summary, "7 jours", [])
    assert cards[0]["confidence"] == level
    assert cards[0]["decisive"] == size
    assert all(c[k] for c in cards for k in ("category", "title", "action", "why", "period", "metric",
                                             "reference", "confidence", "limit", "link"))
    assert all("Point fort" not in c["category"] for c in cards) == (size < 10)
    assert all(c["confidence"] not in {"Bonne", "Modérée"} for c in recommend(summary, "7 jours", ["Trou"]))


def test_contrasts_and_balanced_groups():
    summary = model(["victory"] * 30 + ["defeat"] * 30)
    tips = recommend(summary, "30 jours", [])
    assert tips[0]["title"] == "Hausse à confirmer"
    assert tips[0]["confidence"] == "Modérée"
    assert not any(c["category"].startswith(("Mode", "Carte")) for c in tips)
    close = recommend(model(["victory"]*19 + ["defeat"]*11), "30 jours", [])
    assert all(c["confidence"] == "Exploratoire" for c in close)
    assert any("Brawlers" in c["category"] for c in close)
    assert not any("travailler" in c["category"] for c in close)


def test_gaps_only_when_team_possible():
    day = 86400
    spans = [Membership(A, 0, None), Membership(B, day, 4*day), Membership(B, 9*day, None)]
    gaps = continuity(spans, 0, 10*day, {2*day})
    assert [(a.timestamp(), b.timestamp()) for a, b in gaps] == [(2*day, 4*day)]
    assert not continuity(spans, 3*day, 10*day, set())
    spans.extend([Membership("C", 3*day, 4*day), Membership("D", 1, 2)])
    assert len(continuity(spans, day, 4*day, set())) == 1
    assert not continuity(spans, 9*day, 10*day, set())


def test_trio_player_pool_and_removal(coach, archive_path, monkeypatch):
    guest, owner, org, url, calls = coach
    post(owner, org, "add", tag="CCC", role="captain", roster=1)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("UPDATE esport_members SET joined_at=1")
    rows = [entry(datetime.now(UTC) - timedelta(hours=i), "defeat") for i in range(1, 36)]
    for tag in (A, B):
        save_battles(archive_path, tag, rows)
    page = owner.get(url + "?detail=5")
    assert "#AAA + #BBB + #CCC" in page.text
    assert page.context["rows"][0][1].total == 35
    assert page.context["warnings"] and page.context["gaps"]
    assert page.context["advice"][0]["category"] == "Suivi"
    assert len(owner.get(url + "?detail=6").context["rows"]) == 3
    assert owner.get(url + "?detail=7").status_code == 422
    for card in page.context["advice"]:
        query, fragment = card["link"].split("#")
        assert f'id="{fragment}"' in owner.get(url + "?period=30&kind=trophy" + query).text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "CCC")
    page = owner.get(url + "?detail=6")
    assert "#CCC" not in page.text and not page.context["rows"] and not calls


def test_history_unknown_and_no_new_rights(coach, archive_path):
    guest, owner, org, url, _ = coach
    roster = url.removesuffix("/coach")
    post(owner, org, "role", member=1, roster=1, role="coach")
    with closing(sqlite3.connect(archive_path)) as db, db:
        assert [x[1] for x in role_changes(db, 1)] == ["coach", "starter"]
        db.execute("DELETE FROM coach_roles WHERE member_id=1")
    post(owner, org, "role", member=1, roster=1, role="captain")
    with closing(sqlite3.connect(archive_path)) as db:
        assert [x[1] for x in role_changes(db, 1)] == ["captain", None, None]
    assert "Rôle inconnu" in owner.get(roster).text
    assert "Historique des rôles" not in guest.get(roster).text
    assert login(archive_path, "Captain").get(url).status_code == 404


@pytest.fixture
def beta(coach, archive_path, monkeypatch):
    _, owner, org, url, calls = coach
    admin = login(archive_path, "SiteAdmin")
    set_admin(archive_path, "SiteAdmin", enabled=True)
    for member in (1, 2):
        post(owner, org, "request", roster=1, member=member)
    monkeypatch.setenv("BRAWL_ESPORT_BETA", "1")
    monkeypatch.setenv("BRAWL_ESPORT_CAPACITY", "1")
    return admin


def decide(client, member=1, decision="approved", revision=0, org=1, **fields):
    data = dict(csrf_token=client.session.csrf_token, member=member, decision=decision,
                revision=revision, confirm="yes")
    return client.post(f"/admin/esport/{org}/suivi", data={**data, **fields},
                       follow_redirects=False).status_code


def test_beta_guardrails(beta, coach, archive_path, monkeypatch):
    guest, owner, org, _, calls = coach
    assert decide(owner) == 403
    assert decide(beta, csrf_token="invalid") == 403
    assert decide(beta, confirm="no") == 422
    assert decide(beta, action="archive") == 422
    assert decide(beta, org=2) == 404
    assert decide(beta, decision="captain") == 409
    monkeypatch.delenv("BRAWL_ESPORT_BETA")
    assert decide(beta) == 403
    assert "Examiner la demande" not in beta.get("/admin/esport/1").text
    monkeypatch.setenv("BRAWL_ESPORT_BETA", "1")
    assert "Examiner la demande" in beta.get("/admin/esport/1").text
    assert decide(beta) == 303
    assert decide(beta) == 409
    assert decide(beta, 2) == 409
    assert decide(beta, 1, "suspended", 1) == 303
    assert decide(beta, 1, revision=2) == 303
    assert decide(beta, 1, "suspended", 1) == 409
    assert decide(beta, 2, "denied") == 303
    assert decide(beta, 2, revision=1) == 409
    assert "Autorisée en simulation" in owner.get(org + "/rosters/1").text
    assert "Autorisée en simulation" not in guest.get(org + "/rosters/1").text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "AAA")
    assert decide(beta, 1, "suspended", 3) == 404
    assert A not in beta.get("/admin/esport/1").text
    assert beta.get("/admin/esport").context["beta"]["free"] == 1
    set_admin(archive_path, "SiteAdmin", enabled=False)
    assert decide(beta) == 403 and not calls
    with closing(open_read_only(archive_path)) as db:
        events = db.execute("SELECT event FROM esport_audit WHERE event LIKE 'beta_%' ORDER BY id")
        assert list(events) == [("beta_approved",), ("beta_suspended",), ("beta_approved",), ("beta_denied",)]


def test_shared_tag_and_existing_tracking(beta, coach, archive_path):
    _, owner, org, _, calls = coach
    post(owner, org, "create_roster", name="Autre")
    post(owner, org, "add", roster=2, tag="aaa", role="starter")
    post(owner, org, "request", roster=2, member=3)
    main.app.state.collector.metrics.interval = 900
    assert decide(beta, 1) == decide(beta, 3) == 303
    stats = beta.get("/admin/esport").context
    assert stats["stats"]["authorized"] == 2 and stats["totals"]["pending"] == 1
    assert stats["beta"]["reserved"] == 1 and stats["beta"]["daily"] == 192
    accounts.save_primary_profile(archive_path, owner.session.token, A, "Alpha")
    assert beta.get("/admin/esport").context["beta"]["reserved"] == 0
    assert decide(beta, 2) == 303
    post(owner, org, "archive")
    assert beta.get("/admin/esport").context["beta"]["reserved"] == 0
    assert decide(beta, 2, "suspended", 1) == 404 and not calls


def test_concurrent_last_slot(beta):
    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(lambda member: decide(beta, member), (1, 2))) == [303, 409]
    assert beta.get("/admin/esport").context["beta"]["free"] == 0


def test_pause_on_saturation(beta, monkeypatch):
    collector = main.app.state.collector
    collector.resume_at = collector.timer() + 60
    assert decide(beta) == 409
    collector.resume_at = 0
    collector.metrics.last = Cycle(datetime.now(UTC), failed=1)
    assert decide(beta) == 409
    collector.metrics.last = None
    for raw in ("-1", "0", "21", "bad"):
        monkeypatch.setenv("BRAWL_ESPORT_CAPACITY", raw)
        assert decide(beta) == 409
    assert decide(beta, decision="denied") == 303


@pytest.mark.parametrize("quarantine", [True, False])
def test_restored_decisions_fail_closed(beta, archive_path, tmp_path, quarantine):
    assert decide(beta) == 303
    save_battles(archive_path, A, [entry()])
    copy = tmp_path / "restored.sqlite3"
    backup_database(archive_path, copy)
    prepare_restored_database(copy, quarantine=quarantine)
    verify_database(copy, quarantine=True)
    with closing(sqlite3.connect(copy)) as db, db:
        decisions = db.execute("SELECT state,revision FROM coach_admissions").fetchall()
        assert decisions == ([] if quarantine else [("suspended", 2)])
        db.execute("DROP INDEX coach_decisions")
    with pytest.raises(InvalidBackup):
        verify_database(copy, quarantine=quarantine)


def test_shared_sqlite_load(coach, archive_path, tmp_path, profile, battlelog):
    _, owner, org, _, calls = coach
    rows = [entry(datetime.now(UTC) - timedelta(minutes=i)) for i in range(1, 501)]
    for tag in (A, B):
        save_battles(archive_path, tag, rows)
    gate = Barrier(6)
    requests = []

    def respond(request):
        requests.append(request.url.path)
        return httpx.Response(200, json=battlelog if request.url.path.endswith("/battlelog") else profile)

    collector = Collector(archive_path, lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)))

    async def collect():
        try:
            assert (await collector.collect(Settings.load(), "automatique")).complete
        finally:
            await collector.aclose()

    def concurrent(work):
        gate.wait(timeout=10)
        if work == "coach":
            data = report(archive_path, owner.session, org.split("/")[-1], 1)
            assert data["unique"] == 500
        elif work == "analytics":
            assert play_sessions.report(archive_path, A)["sessions"]
        elif work == "discord":
            with closing(open_read_only(archive_path)) as db:
                data = discord_data.read(db, collector, "historique", [A], {"page": 1})
                assert data["total"] == 500 and "Club" not in repr(data)
        elif work == "collect":
            asyncio.run(collect())
        elif work == "write":
            assert save_battles(archive_path, "NEW", rows[:10]) == 10
        else:
            backup_database(archive_path, tmp_path / "copy.sqlite3")
            verify_database(tmp_path / "copy.sqlite3", quarantine=True)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(concurrent, ("coach", "analytics", "discord", "collect", "write", "backup")))
    assert len(requests) == 2 and not calls
    verify_database(archive_path, quarantine=True)
