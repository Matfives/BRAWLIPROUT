"""Depuis la racine, pytest explicite avec PYTHONPATH=tests. Aucune API distante."""
import asyncio
import json
import sqlite3
from collections import Counter
from contextlib import contextmanager, closing
from pathlib import Path
from statistics import median, quantiles

import httpx
import pytest

from conftest import battlelog, archive_path, client_factory, collector_factory, isolated_config, profile, registration_mailer
from test_stream_multi import Studio, CONFIG
from app import collection, stream_engine, stream_policy
from app.battle_archive import save_battles
from app.config import Settings


def stats(values):
    return [round(x, 3) for x in (median(values), quantiles(values, n=100, method="inclusive")[94], max(values))]


@pytest.mark.parametrize("count", [1, 5, 10, 25, 50])
def test_clock(count, client_factory, archive_path, monkeypatch):
    def api(req):
        tag = req.url.path.split("/")[3]
        journal = req.url.path.endswith("battlelog")
        if not journal:
            latency = (0.25, 0.4, 0.6, 1.25)[len(elapsed) % 4]
            elapsed.append(latency)
            s.now += latency
            observations[tag] += 1
        if tag == users[0].tag and observations[tag] == 15:
            return httpx.Response(429, headers={"Retry-After": "90"})
        if journal and observations[tag] == 30:
            return httpx.Response(503)
        return httpx.Response(200, json={"items": []} if journal else {"name": tag, "trophies": 53000})

    client, calls = client_factory(api)
    s = Studio(client, archive_path)
    s.settings(capacity=count)
    users = [s.user(i+1) for i in range(count)]
    for u in users:
        assert u.act("issue").status_code == 200
    save_battles(s.db, "#NORMAL", [])
    start = s.now
    # Une copie en RAM par scénario. Les lectures OBS, les E/S disque et la concurrence
    # sont mesurées à part. Ici on isole la logique temporelle de l'arbitre.
    for hours in (2, 4, 8):
        s.now = start
        observations = Counter()
        calls.clear()
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db, closing(sqlite3.connect(s.db)) as src, monkeypatch.context() as m:
            src.backup(db)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")

            @contextmanager
            def transaction(_):
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    yield db

            m.setattr(stream_engine, "transaction", transaction)
            m.setattr(stream_engine, "load_automatic_config", lambda: ("test", None))
            c = collection.Collector(s.db, s.engine.collector._client_factory)
            e = c.streaming
            e.clock = c.timer = lambda: s.now
            m.setattr(collection, "monotonic", c.timer)
            # Une seule paire à la fois. Seule la livraison du profil avance le temps.
            def save(tag, result):
                result.archive_count = 0
                result.trophy_progress = True

            m.setattr(c, "_save", save)
            m.setattr(c, "_log_result", lambda *args: None)
            for u in users:
                with transaction(None):
                    stream_engine.command(db, u.id, "start", u.tag, dict(CONFIG, hours=str(hours)), "", start)
            # Pas de changement de droits pendant ce scénario. Relecture aux bornes.
            end = start + hours * 3600
            elapsed, lag = [], []
            reload_db = e.reload

            async def refresh():
                if not e.live or s.now >= end:
                    await reload_db()

            m.setattr(e, "reload", refresh)
            async def play():
                await e.reload()
                normal, manual = start + 10, start
                while s.now < end:
                    if c.cooldown:
                        s.now += c.cooldown
                        continue
                    if s.now >= normal:
                        for tag in ("#LILY", "#JADE", "#ORION"):
                            await c.collect(Settings("test", tag), "automatique", update_legacy=False)
                        normal += 900
                    elif s.now >= manual:
                        tag = users[0].tag
                        await e.tick(e.generation(tag), admin=False)
                        await c.collect_recent(Settings("test", tag))
                        manual += 600
                    else:
                        due = min(e.due.values())
                        s.now = max(s.now, min(normal, manual, end, max(due, e.next_slot)))
                        if s.now >= min(normal, manual, end):
                            continue
                        await e.tick()
                        if c._in_flight:
                            lag.append(s.now-due)
                            await asyncio.gather(*c._in_flight.values())
                s.now = end
                await e.tick()
                assert not e.live and not c._in_flight and not e.due
                await c.aclose()

            asyncio.run(play())
            assert db.execute("SELECT COUNT(*) FROM stream_sessions WHERE reason='expired'").fetchone()[0] == count
            q = stream_policy.quota(db, users[0].id, users[0].tag, end)
            assert q["remaining"] == (8-hours)*3600
            totals = Counter()
            for row in c.metrics.api_summary(24):
                totals[row["origin"]] += row["total"]
            assert sum(totals.values()) == len(calls) == 2*len(elapsed)
            assert totals["automatique"] == 24*hours
            samples = [observations[u.tag] for u in users]
            report = dict(n=count, h=hours, api=totals, pairs=len(elapsed), per_tag=[min(samples), max(samples)],
                          delay_s=stats(lag), duration_s=stats(elapsed), obs_model=2*count*720*hours)
            dest = Path(".pytest_cache") / f"clock-{count}-{hours}.json"
            dest.write_text(json.dumps(report), encoding="utf-8")
