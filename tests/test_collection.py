import asyncio
import logging
import sqlite3
from contextlib import closing

import httpx
import pytest

from app.collection import Collector
from app.config import Settings
from conftest import TEST_TOKEN


def test_callers_share_collection_even_when_one_is_cancelled(archive_path, profile, battlelog, caplog):
    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        requests = []

        async def respond(request):
            requests.append(request.url.path)
            if len(requests) == 2:
                started.set()
            await release.wait()
            payload = battlelog if request.url.path.endswith("/battlelog") else profile
            return httpx.Response(200, json=payload)

        collector = Collector(archive_path, lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)))
        settings = Settings.load()
        first = asyncio.create_task(collector.collect(settings, "automatique"))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            second = asyncio.create_task(collector.collect(settings, "manuelle"))
            await asyncio.sleep(0)
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            release.set()
            result = await asyncio.wait_for(second, timeout=2)
        finally:
            await collector.aclose()

        assert len(requests) == 2
        assert {path.rsplit("/", 1)[-1] for path in requests} == {settings.player_tag, "battlelog"}
        assert result.archive_count == 7
        assert result.trophy_progress.only_baseline
        assert result.profile == profile
        assert result.items == battlelog["items"]

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        asyncio.run(scenario())
    assert caplog.text.count("collecte automatique") == 1
    assert "collecte manuelle" not in caplog.text
    assert "profil=OK | journal=OK (7 reçues)" in caplog.text
    assert TEST_TOKEN not in caplog.text


@pytest.mark.parametrize("failed", ["profile", "battlelog"])
def test_collection_saves_the_successful_route(archive_path, profile, battlelog, failed, caplog):
    def respond(request):
        is_battlelog = request.url.path.endswith("/battlelog")
        if is_battlelog == (failed == "battlelog"):
            return httpx.Response(503, json={"message": TEST_TOKEN})
        return httpx.Response(200, json=battlelog if is_battlelog else profile)

    collector = Collector(archive_path, lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)))
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        result = asyncio.run(collector.collect(Settings.load(), "manuelle"))

    with closing(sqlite3.connect(archive_path)) as connection:
        if failed == "profile":
            assert result.profile_error and result.trophy_progress is None
            assert connection.execute("SELECT COUNT(*) FROM battles").fetchone() == (7,)
            assert "profil=erreur API | journal=OK" in caplog.text
        else:
            assert result.battles_error and result.archive_count is None
            assert connection.execute("SELECT trophies FROM account_trophy_points").fetchone() == (42137,)
            assert "profil=OK | journal=erreur API" in caplog.text
    assert TEST_TOKEN not in caplog.text


def test_last_success_survives_partial_and_failure(archive_path, profile, battlelog):
    async def scenario():
        def respond(request):
            log = request.url.path.endswith("battlelog")
            if attempt == 2 or (attempt == 1 and log):
                return httpx.Response(503)
            return httpx.Response(200, json=battlelog if log else profile)

        collector = Collector(archive_path, lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)))
        try:
            for attempt in range(3):
                result = await collector.collect(Settings.load(), "manuelle")
                if not attempt:
                    assert result.complete
                    success = result.fetched_at
                else:
                    assert not result.complete
                assert result.last_success_at == success
        finally:
            await collector.aclose()
    asyncio.run(scenario())
