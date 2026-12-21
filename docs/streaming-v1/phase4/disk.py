"""Banc local hors suite courante, sur fichiers temporaires et API simulée."""
import asyncio
import json
import sqlite3
import time
import tracemalloc
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from conftest import battlelog, archive_path, client_factory, collector_factory, isolated_config, profile, registration_mailer
from simulation import stats
from test_stream_multi import Studio, lab
from app import stream_admin, stream_policy, stream_engine, stream_stats
from app.battle_archive import save_battles
from app.config import Settings


def measure(fn):
    times = []
    for _ in range(25):
        t = time.perf_counter()
        fn()
        times.append(1000*(time.perf_counter()-t))
    return stats(times)


@pytest.mark.parametrize("size", [10000, 50000, 100000])
def test_db(size, lab):
    s, _ = lab
    s.settings()
    u = s.user(1)
    assert u.act("start").status_code == u.act("refresh").status_code == 200
    with closing(sqlite3.connect(s.db)) as db, db:
        state = db.execute("SELECT state_json FROM stream_sessions").fetchone()[0]
        db.execute("DELETE FROM stream_sessions")
        db.executemany("INSERT INTO stream_sessions VALUES(NULL,?,?,?,?,?,'stop',NULL,?)",
                       ((u.id, u.tag, s.now-i*86400, s.now-i*86400+60, s.now-i*86400+59, state)
                        for i in range(1, 2001)))
        db.execute("INSERT INTO stream_sessions VALUES(NULL,?,?,?,?,NULL,NULL,1,?)",
                   (u.id, u.tag, s.now-28799, s.now+1, state))
        def rows():
            for i in range(size):
                stamp = datetime.fromtimestamp(s.now-120*i, timezone.utc).isoformat(timespec="microseconds")
                yield (u.tag, "time:"+stamp, stamp, '{"battle":{"type":"soloRanked","result":"victory"}}', s.now)
        db.executemany("INSERT INTO battles VALUES(?,?,?,?,?)", rows())
        db.commit()
        plans = set()
        db.set_trace_callback(lambda sql: plans.add(sql) if sql.lstrip().startswith("SELECT") else None)
        def summary():
            rows = list(stream_stats.matches(db, u.tag, s.now-28799, s.now))
            for mode in ("trophies", "ranked", "mixed"):
                stream_stats.summarize(rows, mode, "z", None)
            assert len(rows) == 240
        summary()
        stream_policy.quota(db, u.id, u.tag, s.now)
        stream_engine.read_history(db, u.id, 1)
        db.set_trace_callback(None)
        plan = sorted({row[3] for sql in plans for row in db.execute("EXPLAIN QUERY PLAN "+sql)})
        report = dict(size=size, bytes=s.db.stat().st_size, plans=plan, stats=measure(summary),
                      quota=measure(lambda: stream_policy.quota(db, u.id, u.tag, s.now)),
                      admin=measure(lambda: stream_admin.dashboard(s.db, s.now)),
                      full=measure(lambda: stream_engine.history(s.db, u.id, -1)),
                      page=measure(lambda: stream_engine.history(s.db, u.id, 25)))
    response = u.client.get("/streaming/sessions?history=true")
    report.update(http_bytes=len(response.content), returned=len(response.json()["rows"]))
    Path(f".pytest_cache/db-{size}-{report['returned']}.json").write_text(json.dumps(report))


def test_wall(client_factory, archive_path, monkeypatch):
    async def api(req):
        await asyncio.sleep(.15)
        return httpx.Response(200, json={"items": []} if req.url.path.endswith("battlelog") else
                              {"name": "Orion", "tag": req.url.path.split("/")[3], "trophies": 53000})
    client, calls = client_factory(api)
    c = client.app.state.collector
    def fake():
        async def handler(req):
            calls.append(req.url.path)
            return await api(req)
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))
    c._client_factory = fake
    s = Studio(client, archive_path)
    s.settings()
    users = [s.user(i+1) for i in range(10)]
    tokens = [u.act("issue").json()["token"] for u in users]
    forms = [u.form("start") for u in users]
    config = json.loads(forms[0]["config"])
    edit = dict(forms[0], action="apply", config=json.dumps(dict(config, target=55555, bar="gold")))
    c.timer, s.engine.clock = time.monotonic, time.time
    save_battles(s.db, "#NORMAL", [])
    size = s.db.stat().st_size
    latency, waits, durations, pending, lag, traffic = [], [], [], [], [], []
    original = sqlite3.connect

    class Timed(sqlite3.Connection):
        def execute(self, sql, *args):
            t = time.perf_counter()
            result = super().execute(sql, *args)
            if sql == "BEGIN IMMEDIATE":
                waits.append(1000*(time.perf_counter()-t))
            return result
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: original(*a, **dict(kw, factory=Timed)))
    run = c._run
    async def timed(*args):
        t = time.monotonic()
        result = await run(*args)
        assert result.complete
        durations.append(1000*(time.monotonic()-t))
        return result
    monkeypatch.setattr(c, "_run", timed)
    reserve = c.reserve
    def observe(settings, origin, **kw):
        if origin == "streaming":
            lag.append(time.time()-s.engine.due[settings.player_tag])
        return reserve(settings, origin, **kw)
    monkeypatch.setattr(c, "reserve", observe)

    async def wall():
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            async def submit(u, data):
                res = await http.post("/streaming", data=data, headers={"Cookie": "; ".join(
                    f"{k}={v}" for k,v in u.client.cookies.items())})
                traffic.append(res.status_code)
                assert res.status_code == 200
            async def read(token):
                t = time.monotonic()
                response = await http.get("/overlay/state", headers={"Authorization":"Bearer "+token})
                latency.append(1000*(time.monotonic()-t))
                traffic.append(response.status_code)
                assert response.status_code == 200
            await asyncio.gather(*(submit(u, f) for u, f in zip(users, forms)))
            scheduler = asyncio.create_task(s.engine.run())
            start = time.monotonic()
            try:
                for i in range(16):
                    await asyncio.sleep(max(0, start+5*i-time.monotonic()))
                    jobs = [read(token) for token in tokens*2]
                    if i in (0, 12):
                        jobs.extend(c.collect(Settings("test", t), "automatique", update_legacy=False)
                                    for t in ("#LILY", "#JADE", "#ORION"))
                    if i == 3:
                        jobs.append(submit(users[0], edit))
                    tasks = asyncio.gather(*jobs)
                    await asyncio.sleep(.01)
                    pending.append(len(asyncio.all_tasks()))
                    await tasks
            finally:
                scheduler.cancel()
                await asyncio.gather(scheduler, return_exceptions=True)
                await c.aclose()
            assert len(asyncio.all_tasks()) == 1
    tracemalloc.start()
    asyncio.run(wall())
    memory = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert len(calls) == 2*len(durations) and len(lag) == 20
    assert len(traffic) == 331
    report = dict(api=len(calls), normal=12, obs=len(latency), http=len(traffic), http_ms=stats(latency),
                  collection_ms=stats(durations), lag_s=stats(lag), begin_ms=stats(waits),
                  tasks=max(pending), growth=s.db.stat().st_size-size, python_memory=memory)
    Path(".pytest_cache/wall.json").write_text(json.dumps(report))
