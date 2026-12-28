import asyncio
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.admin_access import set_admin
from app.config import Settings
from app.sqlite_backup import InvalidBackup, backup_database, prepare_restored_database, verify_database
from app.stream_engine import recover
from test_streaming import CONFIG, STUDIO, TAG, setup_studio, state


def sessions(client):
    return client.get(STUDIO + "/sessions?history=true").json()["rows"]


def act(client, form, action, **extra):
    if action not in ("start", "apply"):
        extra.setdefault("generation", sessions(client)[0]["state"]["generation"])
    return client.post(STUDIO, data=dict(form, action=action, **extra))


def test_commands(client_factory, archive_path, tmp_path):
    admin, calls, form = setup_studio(client_factory, archive_path)
    token = admin.post(STUDIO, data=form).json()["token"]
    assert act(admin, form, "start", csrf_token="").status_code == 403
    async def concurrent():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=admin.app), base_url="http://testserver",
                                     cookies=admin.cookies) as client:
            return await asyncio.gather(*(client.post(STUDIO, data=dict(form, action="start")) for _ in range(2)))
    assert sorted(r.status_code for r in asyncio.run(concurrent())) == [200, 409]
    first = sessions(admin)[0]
    assert first["expires_at"] - first["started_at"] == 14400
    assert act(admin, form, "apply", tag="OTHER").status_code == 409
    for _ in range(4):
        assert act(admin, form, "extend").status_code == 200
    assert act(admin, form, "extend").status_code == 409
    assert act(admin, form, "reset").status_code == 422
    assert act(admin, form, "reset", confirm="yes").status_code == 200
    assert act(admin, form, "stop", generation=first["state"]["generation"]).status_code == 409
    assert sessions(admin)[1]["reason"] == "reset"
    assert act(admin, form, "refresh").status_code == 200
    assert len(calls) == 2
    for quarantine in (True, False):
        dest = tmp_path / f"stream{quarantine}.db"
        backup_database(archive_path, dest)
        prepare_restored_database(dest, quarantine=quarantine)
        with sqlite3.connect(dest) as db:
            assert db.execute("SELECT active,reason FROM stream_sessions ORDER BY id DESC").fetchone() == (None, "restored")
            db.execute("DROP INDEX stream_history")
        with pytest.raises(InvalidBackup):
            verify_database(dest, quarantine=quarantine)
    assert state(admin, token).status_code == 200
    recover(archive_path)
    assert sessions(admin)[0]["reason"] == "interrupted"
    assert act(admin, form, "start").status_code == 200
    set_admin(archive_path, "Orion", enabled=False)
    assert state(admin, token).status_code == 404
    with sqlite3.connect(archive_path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        assert db.execute("SELECT reason FROM stream_sessions ORDER BY id DESC").fetchone()[0] == "revoked"
        db.execute("DELETE FROM brawliprout_accounts")
        assert not db.execute("SELECT * FROM stream_sessions").fetchall()


def battle(t, result=None, kind="ranked"):
    return dict(battleTime=datetime.fromtimestamp(t, timezone.utc).isoformat(),
                battle=dict(type=kind, trophyChange=8, mode="brawlBall", result=result))


def test_live(client_factory, archive_path, profile):
    start = 1800000000
    now = [start]
    game = battle(start + 1)
    game["battle"].update(mode="soloShowdown", rank=1)
    items = [battle(start-1, "victory"), game, game, battle(start+2), battle(start+3, "draw"),
             battle(start+4, "defeat", "teamRanked"), battle(start+5, "victory", "soloRanked")]
    profile.update(trophies=52000, rankedSeasonId=3, rankedElo=9312, rankedRankName="Masters I", name="Orion",
                   icon={"id": 28000014})
    def reply(request):
        return httpx.Response(200, json=dict(items=items) if request.url.path.endswith("battlelog") else profile)

    admin, calls, form = setup_studio(lambda: client_factory(reply), archive_path)
    collector = admin.app.state.collector
    engine = collector.streaming
    collector.timer = engine.clock = lambda: now[0]
    config = dict(CONFIG, model="mixed", fields=["player", "trophies", "wins", "streak", "elo", "goal"],
                  start=52000, target=52100, motion="dynamic", caption="CAP SUR 52 100")
    form["config"] = json.dumps(config)
    token = admin.post(STUDIO, data=form).json()["token"]
    assert act(admin, form, "start").status_code == 200
    admin.get(STUDIO)
    assert act(admin, form, "refresh").status_code == 200
    assert act(admin, form, "refresh").status_code == 200
    assert len(calls) == 2
    now[0] += 60
    profile["trophies"] += 140
    profile["rankedElo"] += 35
    assert act(admin, form, "refresh").status_code == 200
    snapshot = sessions(admin)[0]["state"]
    assert snapshot["trophies"] == dict(games=3, wins=1, losses=0, unknown=1, draws=1, best=1, streak=0, rate=100)
    assert snapshot["ranked"]["rate"] == 50 and snapshot["mixed"]["rate"] == 66.7
    payload = state(admin, token).json()
    assert payload["profile"]["wins"] == 2 and "player_tag" not in payload
    assert any(e["kind"] == "celebrate" for e in payload["events"])
    assert len({e["id"] for e in payload["events"]}) == len(payload["events"])
    for _ in range(12):
        assert state(admin, token).json() == payload
    if os.getenv("STUDIO_CAPTURE") == "1":
        out = Path(".pytest_cache")
        (out / "live.json").write_text(json.dumps(payload))
        (out / "sessions.json").write_text(json.dumps(admin.get(STUDIO + "/sessions").json()))
    assert act(admin, form, "apply", config=json.dumps(dict(config, target=53000))).status_code == 200
    assert state(admin, token).json()["config"]["target"] == 53000
    assert sessions(admin)[0]["state"] == snapshot and len(calls) == 4
    now[0] += 60
    profile.update(rankedSeasonId=4, rankedElo=200)
    act(admin, form, "refresh")
    updated = sessions(admin)[0]["state"]
    assert updated["seasonChange"] and "eloGain" not in updated["values"]
    assert not state(admin, token).json()["events"] and updated["mixed"] == snapshot["mixed"]
    assert act(admin, form, "stop").status_code == 200
    frozen = state(admin, token).json()
    collector._latest.clear()
    recover(archive_path)
    assert state(admin, token).json() == frozen and sessions(admin)[0]["reason"] == "stop"
    if os.getenv("STUDIO_CAPTURE") == "1":
        (out / "finished.json").write_text(json.dumps(admin.get(STUDIO + "/sessions").json()))


def test_arbitration(client_factory, archive_path):
    admin, calls, form = setup_studio(client_factory, archive_path)
    collector = admin.app.state.collector
    engine = collector.streaming
    now = [1800000000]
    collector.timer = engine.clock = lambda: now[0]
    act(admin, form, "start")
    generation = engine.live[TAG][0]
    settings = Settings("test", TAG)

    async def scenario():
        await asyncio.gather(engine.tick(), collector.collect(settings, "automatique"), engine.tick(generation))
        assert len(calls) == 2
        await collector.collect(settings, "automatique")
        assert len(calls) == 2
        await collector.collect(Settings("test", "#JADE"), "automatique")
        assert len(calls) == 4
        now[0] += 35
        await engine.tick(generation)
        assert len(calls) == 6 and engine.due[TAG] == now[0] + 60
        now[0] += 25
        await engine.tick()
        assert len(calls) == 6
        now[0] += 35
        await engine.tick()
        await collector.profile_result(TAG)
        await asyncio.gather(*collector._in_flight.values())
        assert len(calls) == 8
        now[0] += 14400
        await engine.tick()
        assert not engine.live and len(calls) == 8
    asyncio.run(scenario())
    assert sessions(admin)[0]["reason"] == "expired"


def test_late_response(client_factory, archive_path, profile):
    admin, calls, form = setup_studio(client_factory, archive_path)
    collector = admin.app.state.collector
    engine = collector.streaming
    act(admin, form, "start")
    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        async def handler(request):
            started.set()
            await release.wait()
            return httpx.Response(200, json=dict(items=[]) if request.url.path.endswith("battlelog") else profile)
        collector._client_factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
        await engine.tick()
        await started.wait()
        await asyncio.to_thread(act, admin, form, "stop")
        frozen = await asyncio.to_thread(sessions, admin)
        release.set()
        await asyncio.gather(*collector._in_flight.values())
        assert frozen == await asyncio.to_thread(sessions, admin)
        assert not engine.live and collector.latest(TAG).profile
    asyncio.run(scenario())


@pytest.mark.parametrize("failure", [403, 503, "timeout", 429])
def test_failure(client_factory, archive_path, profile, failure):
    now = [1800000000]
    ok = [False]
    def reply(request):
        if request.url.path.endswith("battlelog"):
            return httpx.Response(200, json={"items": []})
        if ok[0]:
            return httpx.Response(200, json=profile)
        if failure == "timeout":
            raise httpx.ReadTimeout("private")
        return httpx.Response(failure, headers={"Retry-After": "120"} if len(calls) < 3 else {})

    admin, calls, form = setup_studio(lambda: client_factory(reply), archive_path)
    collector = admin.app.state.collector
    engine = collector.streaming
    collector.timer = engine.clock = lambda: now[0]
    act(admin, form, "start")
    act(admin, form, "refresh")
    data = sessions(admin)[0]["state"]
    assert data["error"] and "success" not in data and "private" not in data["error"]
    if failure == 429:
        assert collector.cooldown == 120
        now[0] += 90
        asyncio.run(collector.collect(Settings("test", "#ABC"), "automatique"))
        act(admin, form, "refresh")
        assert len(calls) == 2
        now[0] += 30
        act(admin, form, "refresh")
        assert collector.cooldown == 60
        now[0] += 60
        act(admin, form, "refresh")
        assert collector.cooldown == 120
    now[0] += 130
    ok[0] = True
    act(admin, form, "refresh")
    data = sessions(admin)[0]["state"]
    assert data["success"] and "trophies" in data["late"]
    ok[0] = False
    now[0] += 60
    act(admin, form, "refresh")
    later = sessions(admin)[0]["state"]
    assert later["values"] == data["values"] and later["error"] and later["success"] == data["success"]


def test_one_hour_and_two_sources(client_factory, archive_path, monkeypatch):
    monkeypatch.setattr("app.streaming.monotonic", lambda: now[0])
    admin, calls, form = setup_studio(client_factory, archive_path)
    collector = admin.app.state.collector
    engine = collector.streaming
    now = [1800000000]
    collector.timer = engine.clock = lambda: now[0]
    token = admin.post(STUDIO, data=form).json()["token"]
    act(admin, form, "start")

    async def simulate():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=admin.app), base_url="http://testserver",
                                     headers={"Authorization": "Bearer " + token}) as source:
            for minute in range(60):
                await engine.tick()
                await asyncio.gather(*collector._in_flight.values())
                if minute % 15 == 0:
                    await collector.collect(Settings("test", TAG), "automatique")
                    await collector.collect(Settings("test", "#JADE"), "automatique")
                for _ in range(12):
                    pair = await asyncio.gather(source.get("/overlay/state"), source.get("/overlay/state"))
                    assert pair[0].status_code == 200 and pair[0].json() == pair[1].json()
                    now[0] += 5
    asyncio.run(simulate())
    totals = {(r["origin"], r["endpoint"]): r["total"] for r in collector.metrics.api_summary(24)}
    assert totals == {("streaming", "profil"): 60, ("streaming", "battlelog"): 60,
                      ("automatique", "profil"): 4, ("automatique", "battlelog"): 4}
    assert len(calls) == 128


def test_scheduler_wake_and_gap(client_factory, archive_path, profile):
    start = 1800000000
    now = [start]
    def reply(request):
        batch = [battle(start+i, "victory") for i in range(25)]
        return httpx.Response(200, json=dict(items=batch) if request.url.path.endswith("battlelog") else profile)

    admin, calls, form = setup_studio(lambda: client_factory(reply), archive_path)
    collector = admin.app.state.collector
    collector.timer = collector.streaming.clock = lambda: now[0]
    act(admin, form, "start")
    now[0] += 30

    async def scenario():
        engine = collector.streaming
        job = asyncio.create_task(engine.run())
        try:
            async with asyncio.timeout(5):
                while not calls or collector._in_flight:
                    await asyncio.sleep(.02)
                assert len(calls) == 2
                now[0] += 14400
                engine.wake.set()
                while engine.live:
                    await asyncio.sleep(.02)
                assert len(calls) == 2
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
    asyncio.run(scenario())
    latest = sessions(admin)[0]
    assert latest["state"]["gap"] and latest["state"]["mixed"]["best"] == 25
    assert latest["reason"] == "expired"

def test_streak_milestone_and_previous_cycle(client_factory, archive_path, profile):
    start = 1800000000
    now = [start]
    profile.update(trophies=100, brawlers=[{"prestigeLevel": 2}])
    batch = []
    def reply(request):
        return httpx.Response(200, json=dict(items=batch) if request.url.path.endswith("battlelog") else profile)

    admin, calls, form = setup_studio(lambda: client_factory(reply), archive_path)
    collector = admin.app.state.collector
    collector.timer = collector.streaming.clock = lambda: now[0]
    form["config"] = json.dumps(dict(CONFIG, model="mixed", fields=["goal", "streak", "losses", "gain"],
                                     start=100, target=200))
    token = admin.post(STUDIO, data=form).json()["token"]
    asyncio.run(collector.collect(Settings("test", TAG), "automatique"))
    act(admin, form, "start")
    act(admin, form, "refresh")
    assert len(calls) == 2
    now[0] += 5
    act(admin, form, "refresh")
    now[0] += 60
    profile.update(trophies=155, brawlers=[{"prestigeLevel": 4}])
    batch.extend([battle(start+7, "victory"), battle(start+15, "victory")])
    act(admin, form, "refresh")
    payload = state(admin, token).json()
    assert [e["kind"] for e in payload["events"]] == ["win", "streak", "milestone"]
    assert sessions(admin)[0]["state"]["values"]["prestigeGain"] == 2
    now[0] += 60
    batch.append(battle(start+70, "defeat"))
    profile.update(trophies=148)
    act(admin, form, "refresh")
    payload = state(admin, token).json()
    assert [e["text"] for e in payload["events"]] == ["-7 trophées entre relevés", "Défaite"]
    assert payload["profile"]["streak"] == 0
    assert act(admin, form, "stop").status_code == 200
    now[0] += 900
    asyncio.run(collector.collect(Settings("test", TAG), "automatique"))
    assert len(calls) == 10 and state(admin, token).json() == payload
