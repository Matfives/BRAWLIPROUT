import asyncio
import sqlite3
from contextlib import closing
from datetime import timedelta

import httpx
import pytest

from app import accounts
from app.battle_archive import save_battles
from app.brawl_api import BrawlAPIError
from app.club_stats import club_admin, membership, observations, report
from app.clubs import change, preferences, utcnow, validate_club
from app.ranked_history import save_ranked_profile
from app.sqlite_backup import InvalidBackup, backup_database, prepare_restored_database, verify_database
from test_admin_analytics import PASSWORD, sign_in


def sample(count=3, tag="#ABC"):
    members = [dict(tag=f"#ABC{i}", name=f"Joueur {i}", role="member" if i else "president",
                    trophies=1000+i) for i in range(count)]
    return dict(tag=tag, name="Orage", description="Club compétitif", type="open", requiredTrophies=0,
                members=members, trophies=sum(m["trophies"] for m in members))


@pytest.mark.parametrize("count", [0, 3, 30])
def test_lookup(client_factory, count):
    client, calls = client_factory(lambda r: httpx.Response(200, json=sample(count)))
    assert client.get("/clubs").status_code == 200
    assert client.get("/clubs?tag=!!").status_code == 422 and not calls
    page = client.get("/clubs?tag=%23abc")
    assert page.status_code == 200 and "Orage" in page.text
    assert page.text.count('data-member=') == count
    if count:
        assert 'href="/joueurs/ABC0"' in page.text
        assert page.context["totals"].winrate is None
    assert len(calls) == 1 and calls[0].url.raw_path.endswith(b"/clubs/%23ABC")
    assert client.post("/clubs/ABC", follow_redirects=False).status_code == 303


@pytest.mark.parametrize("status", [404, 429, 503])
def test_errors_and_backoff(client_factory, status):
    client, calls = client_factory(lambda r: httpx.Response(status, headers={"Retry-After": "120"}))
    assert client.get("/clubs/ABC").status_code == status
    if status == 429:
        assert client.get("/clubs/XYZ").status_code == 429 and len(calls) == 1


def test_favorites_tracking_and_limits(client_factory, archive_path, monkeypatch):
    client, calls = client_factory(lambda r: httpx.Response(200, json=sample()))
    token = sign_in(client, archive_path, "Capitaine")
    page = client.get("/clubs/ABC")
    assert client.post("/clubs/ABC", data={"action": "follow"}).status_code == 403
    csrf = page.context["session_csrf_token"]

    def post(action):
        return client.post("/clubs/ABC", data={"csrf_token": csrf, "action": action})

    assert post("favorite").status_code == 200 and not preferences(archive_path)
    assert "Orage" in client.get("/clubs").text
    assert post("follow").status_code == 200 and club_admin(archive_path) == (1, 3, 0)
    assert len(calls) == 1
    other = accounts.create_account(archive_path, "Second", PASSWORD)
    monkeypatch.setenv("BRAWL_CLUB_USER_LIMIT", "1")
    monkeypatch.setenv("BRAWL_CLUB_GLOBAL_LIMIT", "1")
    for session in (token, other):
        with pytest.raises(ValueError, match="Limite"):
            change(archive_path, session, "#XYZ", "follow", (sample(tag="#XYZ"), utcnow()))
    change(archive_path, other, "#ABC", "follow", (sample(), utcnow()))
    assert len(observations(archive_path, "#ABC")) == 1
    assert post("stop").status_code == 200 and preferences(archive_path)
    change(archive_path, other, "#ABC", "stop")
    assert not preferences(archive_path)
    assert post("remove").status_code == 200
    assert "Orage" not in client.get("/clubs").text


def test_cycles_and_incomplete_roster(archive_path, collector_factory):
    token = accounts.create_account(archive_path, "Compte", PASSWORD)
    change(archive_path, token, "#ABC", "follow", (sample(), utcnow()))
    payload = sample()
    collector, calls = collector_factory(lambda r: httpx.Response(200, json=payload))
    service = collector.clubs
    asyncio.run(service.cycle())
    assert len(calls) == 1 and len(observations(archive_path, "#ABC")) == 2
    assert collector.metrics.api_summary(1)[0]["endpoint"] == "club"
    service.cache.clear()
    payload.pop("members")
    asyncio.run(service.cycle())
    assert service.cycles[0][2] == 1 and len(observations(archive_path, "#ABC")) == 2
    with pytest.raises(BrawlAPIError):
        validate_club(dict(sample(), memberCount=30), "#ABC")


def test_membership_and_changes(archive_path):
    now = utcnow()
    first = sample()
    second = sample()
    second["members"][0].update(trophies=1010, role="senior")
    second["members"][2]["tag"] = "#NEW"
    second["trophies"] += 10
    points = [(first, now-timedelta(days=2)), (second, now-timedelta(hours=1))]
    assert not membership(points[:1])[1]
    assert len(membership(points)[1]) == 2
    assert len(membership(points + [(first, now)])[1]) == 3
    data = report(archive_path, second, points + [(second, now)], 7, now)
    assert {e[2] for e in data["events"]} == {"Arrivée", "Départ confirmé", "Changement de rôle"}
    assert data["leaders"][0]["delta"] == data["changes"][1] == 10
    assert data["measured"] == 2 and data["changes"][7] == 10
    assert data["periods"][7].coverage == "Période partielle"


def test_participations_and_coverage(archive_path):
    now = utcnow()
    token = accounts.create_account(archive_path, "Membre", PASSWORD)
    accounts.save_primary_profile(archive_path, token, "#ABC0", "Joueur")
    save_ranked_profile(archive_path, "#ABC0", {"rankedElo": 0}, now)
    for i, results in enumerate([["victory", "defeat"], ["victory"]]):
        save_battles(archive_path, f"#ABC{i}", [
            {"battleTime": (now-timedelta(hours=j)).isoformat(), "battle": {"type":"soloRanked", "result":r}}
            for j,r in enumerate(results)])
    data = report(archive_path, sample(), [], 7, now)
    assert data["totals"].winrate == pytest.approx(200/3)
    assert data["members"][0]["elo"] == 0 and data["members"][2]["rate"] is None
    assert (data["active"], data["tracked"], data["games"]) == (2,1,3)


def test_quarantine_keeps_clubs_but_stops_collection(archive_path, tmp_path):
    token = accounts.create_account(archive_path, "Membre", PASSWORD)
    save_battles(archive_path, "#ABC0", [])
    verify_database(archive_path, quarantine=True)
    for action in ("favorite", "follow"):
        change(archive_path, token, "#ABC", action, (sample(), utcnow()))
    save_ranked_profile(archive_path, "#ABC0", {"rankedElo": 500}, utcnow())
    dest = tmp_path / "restored.sqlite3"
    backup_database(archive_path, dest)
    prepare_restored_database(dest, quarantine=True)
    assert not preferences(dest) and preferences(archive_path)
    assert preferences(dest, 1)["#ABC"]["favorite"]
    assert observations(dest, "#ABC") == observations(archive_path, "#ABC")
    with closing(sqlite3.connect(dest)) as db:
        db.execute("ALTER TABLE club_snapshots ADD COLUMN extra TEXT")
    with pytest.raises(InvalidBackup):
        verify_database(dest, quarantine=True)


def test_shared_club_cycle_and_activation_budget(archive_path, collector_factory, monkeypatch):
    monkeypatch.setenv("BRAWL_CLUB_INTERVAL_MINUTES", "45")
    for name in ("Coach", "Manager"):
        token = accounts.create_account(archive_path, name, PASSWORD)
        change(archive_path, token, "#ABC", "follow", (sample(), utcnow()))
    collector, calls = collector_factory(lambda r: httpx.Response(200, json=sample()))
    service = collector.clubs
    assert service.interval == 45

    async def run():
        task = asyncio.create_task(service.run())
        try:
            async with asyncio.timeout(5):
                while not service.cycles:
                    await asyncio.sleep(.01)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    assert len(calls) == 1 and len(observations(archive_path, "#ABC")) == 2
    for _ in range(10):
        service.reserve_activation(1)
    with pytest.raises(BrawlAPIError):
        service.reserve_activation(1)
    service.reserve_activation(2)


def test_overlapping_members_and_ranked_breakdown(archive_path):
    token = accounts.create_account(archive_path, "Coach", PASSWORD)
    accounts.save_primary_profile(archive_path, token, "#ABC0", "Joueur")
    now = utcnow()
    for tag in ("#XYZ", "#ABC"):
        change(archive_path, token, tag, "follow", (sample(tag=tag), now))
    assert club_admin(archive_path) == (2, 3, 1)
    event = {"mode": "heist", "map": "Safe Zone"}
    teams = [[{"tag": "#ABC0", "brawler": {"id": 16000001, "name": "COLT"}}]]
    save_battles(archive_path, "#ABC0", [
        {"battleTime": (now-timedelta(hours=i)).isoformat(), "event": event,
         "battle": {"type": kind, "result": "victory", "teams": teams}}
        for i, kind in enumerate(("teamRanked", "ranked"))])
    result = report(archive_path, sample(), [], 1, now)
    assert result["games"] == 2 and result["totals"].total == 1
    assert all(rows[0][1].victories == 1 for rows in result["groups"].values())


def test_member_icon_without_player_lookup(client_factory):
    club = sample()
    club["members"][0]["icon"] = {"id": 28000014}
    client, calls = client_factory(lambda r: httpx.Response(200, json=club))
    page = client.get("/clubs/ABC")
    assert "/profile-icons/regular/28000014.png" in page.text
    assert "icon" not in page.context["club"]["members"][0]
    assert len(calls) == 1
