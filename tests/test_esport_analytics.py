import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app import accounts, esport_analytics as analytics
from app.account_pages import AccountSession
from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.esport_history import Membership
from app.esport_matches import attribute
from app.sqlite_backup import backup_database, prepare_restored_database, verify_database
from test_admin_analytics import PASSWORD, configure_umami
from test_esport import login, post

UTC = timezone.utc
T = datetime(2026, 12, 1, 10, tzinfo=UTC)
A, B = "#AAA", "#BBB"


def entry(when=T, outcome="victory", mode="gemGrab", kind="ranked", sides=None):
    sides = sides or [[A, B, "#CCC"], ["#DDD", "#EEE", "#FFF"]]
    teams = [[{"tag": tag, "brawler": {"id": 16000000 + i}} for i, tag in enumerate(team)]
             for team in sides]
    return {"battleTime": when.isoformat(), "event": {"id": 15000001, "mode": mode, "map": "Mine"},
            "battle": {"type": kind, "mode": mode, "result": outcome, "teams": teams}}


def resolve(*views, tags=(A, B), rivals=None):
    rows = [(T.isoformat(), tag, json.dumps(record)) for tag, record in views]
    intervals = [Membership(tag, 1, None) for tag in tags]
    matches, excluded = attribute(rows, intervals, rivals or {})
    assert sum(m.sources for m in matches) + sum(excluded.values()) == len(rows)
    return matches, excluded


def test_canonical_lineups_and_utc():
    first = entry()
    second = deepcopy(first)
    second["battleTime"] = "2026-12-01T11:00:00+01:00"
    second["battle"]["teams"].reverse()
    second["battle"]["teams"][1].reverse()
    second["battle"]["teams"][1][1]["tag"] = "bbb"
    second["battle"]["trophyChange"] = 9
    [match], excluded = resolve((A, first), (B, second))
    assert not excluded and match.sources == 2 and match.players == (A, B)
    assert match.outcome == "victory" and match.picks == ((A, 16000000), (B, 16000001))


@pytest.mark.parametrize("difference", ["event", "mode", "type", "enemy", "lineup", "pick", "result", "map"])
def test_disagreement_is_not_silently_counted(difference):
    first, second = entry(), entry()
    battle, event = second["battle"], second["event"]
    if difference == "event":
        event["id"] += 1
    elif difference == "mode":
        event["mode"] = battle["mode"] = "heist"
    elif difference == "type":
        battle["type"] = "soloRanked"
    elif difference == "enemy":
        battle["teams"][1][0]["tag"] = "#ZZZ"
    elif difference == "lineup":
        battle["teams"][0][2]["tag"] = "#ZZZ"
    elif difference == "pick":
        battle["teams"][0][0]["brawler"]["id"] += 4
    elif difference == "result":
        battle["result"] = "defeat"
    else:
        event["map"] = "Another"
    matches, reasons = resolve((A, first), (B, second))
    assert not matches and reasons == {"ambiguous": 2}


def test_disjoint_matches_same_second_and_same_event():
    other = entry(sides=[["#JJJ", "#KKK", "#LLL"], ["#MMM", "#NNN", "#OOO"]])
    matches, _ = resolve((A, entry()), ("#JJJ", other), tags=(A, B, "#JJJ", "#KKK"))
    assert len(matches) == 2


def test_unknown_missing_pick_and_competing_rosters():
    other = entry(outcome=None)
    del other["battle"]["teams"][0][1]["brawler"]
    [match], _ = resolve((A, entry()), (B, other))
    assert match.outcome == "unknown" and match.picks == ((A, 16000000),)
    rivals = {B: [(2, 1, None)], "#CCC": [(2, 1, int(T.timestamp()))]}
    assert resolve((A, entry()), rivals=rivals)[0]
    rivals["#CCC"] = [(2, 1, None)]
    assert resolve((A, entry()), rivals=rivals)[1]["ambiguous"] == 1
    assert resolve((A, entry()), tags=(A, "#DDD"))[1]["alone"] == 1
    assert resolve((A, entry()), tags=(A, B, "#DDD"))[1]["ambiguous"] == 1


@pytest.mark.parametrize("mode,teams,size,rank,expected", [
    ("duoShowdown", 5, 2, 3, "draw"), ("duoShowdown", 5, 2, 5, "defeat"),
    ("trioShowdown", 4, 3, 1, "victory"), ("trioShowdown", 4, 3, 5, "unknown"),
    ("gemGrab5V5", 2, 5, None, "victory"),
])
def test_special_formats_use_central_results(mode, teams, size, rank, expected):
    sides = [[f"#P{i}{j}" for j in range(size)] for i in range(teams)]
    sides[0][:2] = [A, B]
    raw = entry(mode=mode, sides=sides)
    raw["battle"]["rank"] = rank
    assert resolve((A, raw))[0][0].outcome == expected
    if mode == "duoShowdown":
        other = deepcopy(raw)
        other["battle"]["rank"] = 2
        assert resolve((A, raw), (B, other))[1]["ambiguous"] == 2


def test_incomplete_and_untrusted_inputs():
    assert resolve((A, entry(mode="soloShowdown")))[1]["format"]
    assert resolve((A, entry(mode="duels")))[1]["format"]
    assert resolve((A, entry(kind="friendly")))[1]["kind"]
    assert resolve((A, entry(sides=[[A, B]])))[1]["teams"]
    assert resolve((A, entry(sides=[[A, B, A], ["#X", "#Y", "#Z"]])))[1]["teams"]
    assert resolve((A, entry(T + timedelta(seconds=1))))[1]["payload"]
    raw = entry()
    del raw["event"]["id"]
    assert resolve((A, raw))[1]["event"]
    assert attribute([(T.isoformat(), A, b"not-json")], [], {})[1]["payload"]


@pytest.fixture
def coach(client_factory, archive_path):
    guest, calls = client_factory()
    owner = login(archive_path, "Owner")
    org = post(owner, "/esport", "create", name="Club", visibility="public")
    roster = post(owner, org, "create_roster", name="Main", visibility="public")
    for tag in (A, B):
        post(owner, org, "add", tag=tag, role="starter", roster=1)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("UPDATE esport_members SET joined_at=1")
    return guest, owner, org, roster + "/coach", calls


def test_private_even_on_public_roster_and_without_cache(coach, archive_path, monkeypatch):
    guest, owner, org, url, calls = coach
    configure_umami(monkeypatch)
    other = login(archive_path, "Other")
    set_admin(archive_path, "Other", enabled=True)
    assert guest.get(url, follow_redirects=False).status_code == 303
    assert other.get(url).status_code == 404
    assert url not in guest.get(url.removesuffix("/coach")).text
    assert url in owner.get(url.removesuffix("/coach")).text
    assert owner.post(url).status_code == 405
    assert owner.get(url + "?period=14").status_code == 422
    assert owner.get(url + "?kind=mixed").status_code == 422
    assert owner.get(url + "?page=0").status_code == 422
    response = owner.get(url)
    assert response.status_code == 200 and "Aucune partie attribuable" in response.text
    assert "brawl-analytics" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "noindex" in response.headers["x-robots-tag"]
    post(owner, org, "invite", username="Other")
    post(other, "/esport", "accept", invite=1)
    assert other.get(url).status_code == 200
    own = post(other, "/esport", "create", name="Other")
    assert other.get(own + "/rosters/1/coach").status_code == 404
    post(owner, org, "demote", account=other.session.account.id)
    assert other.get(url).status_code == 404
    post(owner, org, "edit", name="Club", visibility="private")
    assert other.get(url).status_code == 404
    assert calls == []


def test_windows_results_and_withdrawals(coach, archive_path, monkeypatch):
    _, owner, _, url, calls = coach
    now = datetime.now(UTC)
    rows = [entry(now - timedelta(days=day), result) for day, result in
            [(1, "victory"), (8, "defeat"), (35, "draw"), (100, None)]]
    rows[0]["event"]["id"] = 15000555
    rows[0]["event"]["map"] = "<script>alert(1)</script>"
    rows += [entry(now - timedelta(days=2), kind="teamRanked"), entry(now - timedelta(days=3), mode="duels")]
    save_battles(archive_path, A, rows + [{"battleTime": "invalid"}])
    save_battles(archive_path, B, rows[:1])
    for period, expected in [("7", 1), ("30", 2), ("90", 3), ("all", 4)]:
        data = owner.get(url + "?period=" + period).context
        assert data["summary"]["total"].total == expected
        assert data["duplicates"] == data["rejected"] == data["undated"] == 1
        assert data["observed"] == expected + 3
        assert data["counts"]["rank"] == 1
    assert data["archived"] is not None
    assert data["summary"]["total"].winrate == 50
    assert data["summary"]["total"].unknown == data["summary"]["total"].draws == 1
    assert data["summary"]["participations"] == 8
    assert data["summary"]["tables"][3][1][0][1].total == 4
    assert "&lt;script&gt;" in owner.get(url + "?detail=1").text
    assert owner.get(url + "?kind=rank").context["summary"]["total"].total == 1
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "bbb")
    result = owner.get(url + "?detail=2")
    assert B not in result.text and result.context["unique"] == 0
    assert calls == []


def test_membership_intervals_and_archival(coach, archive_path):
    _, owner, org, url, _ = coach
    stamp = int((datetime.now(UTC) - timedelta(hours=1)).timestamp())
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("UPDATE esport_members SET joined_at=?,left_at=? WHERE player_tag=?", (stamp, stamp+2, B))
        db.execute("UPDATE esport_rosters SET archived_at=?", (stamp+3,))
    for tag in (A, B):
        save_battles(archive_path, tag, [entry(datetime.fromtimestamp(stamp + offset, UTC))
                                         for offset in (-1, 0, 1, 2, 3, 4)])
    page = owner.get(url + "?detail=2")
    assert page.context["observed"] == 6 and page.context["unique"] == 2
    assert page.context["excluded"]["alone"] == 2
    assert "#BBB · Ancien" in page.text
    post(owner, org, "archive")
    assert owner.get(url).context["unique"] == 2


def test_conflicting_private_roster_redacted(coach, archive_path):
    _, owner, _, url, _ = coach
    other = login(archive_path, "Hidden")
    org = post(other, "/esport", "create", name="PrivateOrg")
    post(other, org, "create_roster", name="PrivateTeam")
    for tag in (A, B):
        post(other, org, "add", tag=tag, role="starter", roster=2)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("UPDATE esport_members SET joined_at=1")
    save_battles(archive_path, A, [entry(datetime.now(UTC) - timedelta(seconds=1))])
    response = owner.get(url)
    assert response.context["excluded"]["ambiguous"] == 1
    assert response.context["unique"] == 0
    assert "PrivateOrg" not in response.text and "PrivateTeam" not in response.text


def test_truncation_drops_the_whole_boundary_and_releases_slots(coach, archive_path, monkeypatch):
    _, owner, _, url, _ = coach
    now = datetime.now(UTC)
    for tag in (A, B):
        save_battles(archive_path, tag, [entry(now - timedelta(minutes=i)) for i in range(1, 4)])
    monkeypatch.setattr(analytics, "MAX_ROWS", 3)
    page = owner.get(url)
    assert "Historique partiel" in page.text
    assert page.context["observed"] == 2 and page.context["unique"] == 1
    monkeypatch.setattr(analytics, "MAX_INTERVALS", 1)
    assert owner.get(url).status_code == 503
    monkeypatch.setattr(analytics, "MAX_INTERVALS", 2)
    with analytics.SLOTS, analytics.SLOTS:
        assert owner.get(url).status_code == 503
    assert owner.get(url).status_code == 200


def test_volume_progression_and_pagination(coach, archive_path):
    _, owner, _, url, _ = coach
    now = datetime.now(UTC)
    rows = [entry(now - timedelta(minutes=i), "victory" if i <= 18 else "defeat") for i in range(1, 25)]
    for i, row in enumerate(rows):
        row["event"]["id"] += i
    save_battles(archive_path, A, rows)
    page = owner.get(url + "?detail=1&page=2")
    assert len(page.context["rows"]) == 12 and page.context["pages"] == 2
    summary = page.context["summary"]
    assert summary["total"].winrate == 75 and summary["delta"] == 50
    assert summary["notes"][0][1].total == 24
    assert [analytics.volume(i) for i in (0, 9, 10, 29, 30, 99, 100, 299, 300)] == [
        "Insuffisant", "Insuffisant", "Faible", "Faible", "Modéré", "Modéré",
        "Bon volume", "Bon volume", "Volume important"]


@pytest.mark.parametrize("quarantine", [False, True])
def test_restore_no_schema_change(coach, archive_path, tmp_path, quarantine):
    _, owner, org, url, _ = coach
    save_battles(archive_path, A, [entry(datetime.now(UTC) - timedelta(minutes=10))])
    with closing(sqlite3.connect(archive_path)) as db:
        before = db.execute("SELECT * FROM sqlite_schema").fetchall()
        assert owner.get(url).context["unique"] == 1
        assert before == db.execute("SELECT * FROM sqlite_schema").fetchall()
    copy = tmp_path / "restored.sqlite3"
    backup_database(archive_path, copy)
    prepare_restored_database(copy, quarantine=quarantine)
    verify_database(copy, quarantine=True)
    assert accounts.read_account(copy, owner.session.token) is None
    token = accounts.authenticate(copy, "Owner", PASSWORD)
    if quarantine:
        assert not token
        with pytest.raises(HTTPException):
            analytics.report(copy, owner.session, org.split("/")[-1], 1)
    else:
        session = AccountSession(accounts.read_account(copy, token), token)
        with ThreadPoolExecutor(max_workers=2) as pool:
            reports = pool.map(lambda _: analytics.report(copy, session, org.split("/")[-1], 1), range(2))
            assert [r["unique"] for r in reports] == [1, 1]


def test_legacy_archive_and_same_player_collision(coach, archive_path):
    _, owner, _, url, _ = coach
    raw = entry(datetime.now(UTC) - timedelta(minutes=5))
    second = deepcopy(raw)
    second["battle"]["result"] = "defeat"
    assert save_battles(archive_path, A, [raw, second]) == 1
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("DROP INDEX battles_archived_at")
        db.execute("ALTER TABLE battles DROP COLUMN archived_at")
    result = owner.get(url)
    assert result.context["unique"] == 1 and result.context["archived"] is None
    assert "Horodatage indisponible" in result.text
    assert result.context["summary"]["corroborated"] == 0


def test_byte_limit_and_oversize_payload(coach, archive_path, monkeypatch):
    _, owner, _, url, _ = coach
    now = datetime.now(UTC) - timedelta(minutes=1)
    large = entry(now)
    large["data"] = "a" * (analytics.MAX_ITEM + 1)
    save_battles(archive_path, A, [large, entry(now - timedelta(minutes=1))])
    data = owner.get(url).context
    assert data["excluded"]["payload"] == 1 and data["unique"] == 1
    monkeypatch.setattr(analytics, "MAX_BYTES", 10)
    data = owner.get(url).context
    assert data["partial"] and data["unique"] == 0
