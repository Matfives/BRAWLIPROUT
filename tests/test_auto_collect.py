import asyncio
import logging
import re
import sqlite3
from collections import Counter
from contextlib import closing
from threading import Event

import httpx
import pytest

from app import collection, config, main
from conftest import TEST_TOKEN


def test_interval_defaults_to_fifteen_minutes_and_can_be_set_in_dotenv(monkeypatch):
    assert config.load_collect_interval() == 900
    config.ENV_FILE.write_text("BRAWL_COLLECT_INTERVAL_SECONDS=30\n", encoding="utf-8")
    assert config.load_collect_interval() == 30
    monkeypatch.setenv("BRAWL_COLLECT_INTERVAL_SECONDS", "15")
    assert config.load_collect_interval() == 15
    monkeypatch.setenv("BRAWL_COLLECT_INTERVAL_SECONDS", "  ")
    assert config.load_collect_interval() == 900


@pytest.mark.parametrize("value", ["0", "-1", "inf", "nan", "invalide"])
def test_invalid_interval_keeps_the_default(monkeypatch, value, caplog):
    monkeypatch.setenv("BRAWL_COLLECT_INTERVAL_SECONDS", value)
    assert config.load_collect_interval() == 900
    assert "BRAWL_COLLECT_INTERVAL_SECONDS invalide" in caplog.text


@pytest.mark.parametrize("local_dashboard", ["1", "0"])
def test_startup_collects_without_a_page_visit(collector_factory, archive_path, caplog, monkeypatch, local_dashboard):
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", local_dashboard)

    async def scenario():
        collector, requests = collector_factory()
        async with asyncio.timeout(3):
            async with main.app.router.lifespan_context(main.app):
                assert sum(task.get_name() == "brawl-collect-schedule" for task in asyncio.all_tasks()) == 1
                while collector.latest("#2ABC123") is None:
                    await asyncio.sleep(0.01)

        assert {request.url.raw_path for request in requests} == {
            b"/v1/players/%232ABC123", b"/v1/players/%232ABC123/battlelog"
        }
        assert len(requests) == 2
        with closing(sqlite3.connect(archive_path)) as connection:
            assert connection.execute("SELECT COUNT(*) FROM battles").fetchone() == (7,)
            assert connection.execute("SELECT trophies FROM account_trophy_points").fetchone() == (42137,)
            assert connection.execute("SELECT COUNT(*) FROM brawler_trophy_points").fetchone() == (2,)

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        asyncio.run(scenario())
    assert re.search(r"\d\d:\d\d:\d\d\+00:00 collecte automatique \| profil=OK \| journal=OK", caplog.text)
    assert TEST_TOKEN not in caplog.text


def test_dashboard_opens_while_collecting_and_click_joins(collector_factory, monkeypatch, profile, battlelog):
    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        manual_started = asyncio.Event()
        routes = []

        async def respond(request):
            routes.append(request.url.path)
            if len(routes) == 2:
                started.set()
            await release.wait()
            payload = battlelog if request.url.path.endswith("/battlelog") else profile
            return httpx.Response(200, json=payload)

        collector, _ = collector_factory(respond)
        collect = collector.collect

        async def track_manual(settings, origin, **kwargs):
            if origin == "manuelle":
                manual_started.set()
            return await collect(settings, origin, **kwargs)

        monkeypatch.setattr(collector, "collect", track_manual)
        async with asyncio.timeout(3):
            async with main.app.router.lifespan_context(main.app):
                await started.wait()
                transport = httpx.ASGITransport(app=main.app)
                async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                    opening = await client.get("/local/tableau-de-bord")
                    assert opening.status_code == 200
                    assert "Collecte en cours" in opening.text
                    assert 'name="refresh" value="1"' in opening.text

                    refresh = asyncio.create_task(client.get("/local/tableau-de-bord?refresh=1"))
                    try:
                        await manual_started.wait()
                        assert not refresh.done()
                        assert len(routes) == 2
                    finally:
                        release.set()
                        response = await refresh
                    assert response.status_code == 200
                    assert "7 parties archivées" in response.text
                    assert "Suivi commencé aujourd’hui" in response.text
                    assert response.text.count('<li class="battle-row">') == 5

                    passive = await client.get("/local/tableau-de-bord")
                    assert "ProutMan" in passive.text
                    assert "7 parties archivées" in passive.text
                    assert len(routes) == 2

    asyncio.run(scenario())


def test_periodic_collection_recovers_after_a_route_fails(collector_factory, monkeypatch, profile, battlelog):
    monkeypatch.setenv("BRAWL_COLLECT_INTERVAL_SECONDS", "0.05")

    async def scenario():
        results = asyncio.Queue()
        attempts = Counter()

        def respond(request):
            route = "journal" if request.url.path.endswith("/battlelog") else "profil"
            attempts[route] += 1
            if route == "journal":
                return httpx.Response(503) if attempts[route] == 1 else httpx.Response(200, json=battlelog)
            return httpx.Response(200, json={**profile, "trophies": profile["trophies"] + attempts[route] - 1})

        collector, _ = collector_factory(respond)
        collect = collector.collect

        async def track(settings, origin, **kwargs):
            result = await collect(settings, origin, **kwargs)
            results.put_nowait(result)
            return result

        monkeypatch.setattr(collector, "collect", track)
        async with asyncio.timeout(3):
            async with main.app.router.lifespan_context(main.app):
                first = await results.get()
                assert first.battles_error and first.trophy_progress.only_baseline
                second = await results.get()
                assert second.battles_error is None and second.archive_count == 7
                assert second.trophy_progress.delta == 1

        assert attempts == {"profil": 2, "journal": 2}

    asyncio.run(scenario())


def test_shutdown_cancels_the_scheduler_and_pending_http(collector_factory):
    async def scenario():
        started = asyncio.Event()
        routes = []
        cancelled = []

        async def respond(request):
            routes.append(request.url.path)
            if len(routes) == 2:
                started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.append(request.url.path)
                raise

        collector, _ = collector_factory(respond)
        async with asyncio.timeout(3):
            async with main.app.router.lifespan_context(main.app):
                await started.wait()
                assert collector.is_collecting("#2ABC123")

        assert sorted(cancelled) == sorted(routes)
        assert not collector.is_collecting("#2ABC123")
        assert not any(task.get_name() == "brawl-collect-schedule" for task in asyncio.all_tasks())

    asyncio.run(scenario())


def test_shutdown_lets_a_started_sqlite_write_finish(collector_factory, monkeypatch, archive_path):
    async def scenario():
        loop = asyncio.get_running_loop()
        saving = asyncio.Event()
        stopping = asyncio.Event()
        request_stop = asyncio.Event()
        release = Event()
        save_battles = collection.save_battles

        def hold_write(path, tag, items, write):
            loop.call_soon_threadsafe(saving.set)
            assert release.wait(timeout=3)
            return save_battles(path, tag, items, write)

        collector, _ = collector_factory()
        close = collector.aclose

        async def track_close():
            stopping.set()
            await close()

        async def run_server():
            async with main.app.router.lifespan_context(main.app):
                await request_stop.wait()

        monkeypatch.setattr(collection, "save_battles", hold_write)
        monkeypatch.setattr(collector, "aclose", track_close)
        server = asyncio.create_task(run_server())
        async with asyncio.timeout(3):
            try:
                await saving.wait()
                request_stop.set()
                await stopping.wait()
                finished, _ = await asyncio.wait({server}, timeout=0.02)
                assert not finished
            finally:
                request_stop.set()
                release.set()
            await server

        with closing(sqlite3.connect(archive_path)) as connection:
            assert connection.execute("SELECT COUNT(*) FROM battles").fetchone() == (7,)

    asyncio.run(scenario())
