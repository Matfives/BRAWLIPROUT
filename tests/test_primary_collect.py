import asyncio
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from time import monotonic

import httpx
import pytest

from app import accounts, brawl_api, main
from app.battle_archive import read_archive
from app.collection import _collect_cycle
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from conftest import TEST_TOKEN

MATFIVES, JADE, FAVORITE = "#2ABC123", "#8JADE", "#9FAVORI"
SHELLY = 16000000


@pytest.fixture
def player_reply(profile):
    def respond(request):
        tag = request.url.path.split("/")[3]
        if request.url.path.endswith("/battlelog"):
            return httpx.Response(200, json={"items": [{
                "battleTime": "20261208T090000.000Z",
                "event": {"mode": "brawlBall", "map": f"Arène {tag}"},
                "battle": {"type": "ranked", "trophyChange": 8, "result": "victory", "teams": [
                    [{"tag": tag, "brawler": {"id": SHELLY, "name": "SHELLY"}}],
                ]},
            }]})
        return httpx.Response(200, json={**profile, "tag": tag})

    return respond


def choose_profile(path, username, tag):
    token = accounts.create_account(path, username, "phrase-secrète-pour-tests")
    assert accounts.save_primary_profile(path, token, tag, username)
    return token


def assert_collected_once(requests, *tags):
    assert Counter(request.url.path for request in requests) == Counter(
        f"/v1/players/{tag}{suffix}" for tag in tags for suffix in ("", "/battlelog")
    )


async def wait_for_collection(collector, tag):
    while collector.latest(tag) is None:
        await asyncio.sleep(0.01)


def test_startup_collects_main_profiles_without_legacy_tag_or_browser(
    collector_factory, archive_path, player_reply, monkeypatch, caplog,
):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    mathis = choose_profile(archive_path, "Mathis", MATFIVES)
    jade = choose_profile(archive_path, "Jade", JADE)
    assert accounts.set_favorite(archive_path, mathis, FAVORITE, name="Favori seul")
    accounts.end_session(archive_path, mathis)
    accounts.end_session(archive_path, jade)
    collector, requests = collector_factory(player_reply)

    async def scenario():
        async with asyncio.timeout(4):
            async with main.app.router.lifespan_context(main.app):
                await wait_for_collection(collector, JADE)

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        asyncio.run(scenario())

    assert_collected_once(requests, MATFIVES, JADE)
    for tag in (MATFIVES, JADE):
        count, battles = read_archive(archive_path, tag)
        assert count == 1
        assert battles[0]["battle"]["teams"][0][0]["tag"] == tag
        assert f"collecte automatique | profil=OK | journal=OK (1 reçues) | joueur={tag}" in caplog.text
    assert read_archive(archive_path, FAVORITE) == (0, [])
    assert TEST_TOKEN not in caplog.text


def test_shared_tag_is_collected_once_and_only_legacy_tag_updates_local_goals(
    collector_factory, archive_path, player_reply,
):
    for username in ("Mathis", "Camille", "Sacha"):
        choose_profile(archive_path, username, " 2abc123 ")
    jade = choose_profile(archive_path, "Jade", JADE)
    jade_id = accounts.read_account(archive_path, jade).id
    save_prestige_goal(archive_path, MATFIVES, SHELLY, "Shelly", 1)
    save_prestige_goal(archive_path, JADE, SHELLY, "Shelly", 1)
    save_prestige_goal(archive_path, JADE, SHELLY, "Shelly", 1, account_id=jade_id)
    collector, requests = collector_factory(player_reply)

    asyncio.run(_collect_cycle(collector, 600))

    assert_collected_once(requests, MATFIVES, JADE)
    assert read_prestige_goals(archive_path, MATFIVES)[0].reached
    assert not read_prestige_goals(archive_path, JADE)[0].reached
    assert read_prestige_goals(archive_path, JADE, account_id=jade_id)[0].reached


def test_preferences_are_reread_each_cycle_and_survive_restart(
    collector_factory, archive_path, player_reply, monkeypatch,
):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    mathis = choose_profile(archive_path, "Mathis", MATFIVES)
    camille = choose_profile(archive_path, "Camille", MATFIVES)
    collector, requests = collector_factory(player_reply)

    async def scenario():
        await _collect_cycle(collector, 600)
        assert_collected_once(requests, MATFIVES)
        initial_archive = read_archive(archive_path, MATFIVES)
        assert initial_archive[0] == 1

        assert accounts.save_primary_profile(archive_path, mathis, JADE, "Jade", expected_tag=MATFIVES)
        requests.clear()
        await _collect_cycle(collector, 600)
        assert_collected_once(requests, MATFIVES, JADE)

        assert accounts.save_primary_profile(archive_path, camille, JADE, "Jade", expected_tag=MATFIVES)
        requests.clear()
        await _collect_cycle(collector, 600)
        assert_collected_once(requests, JADE)
        assert read_archive(archive_path, MATFIVES) == initial_archive
        await collector.aclose()

        restarted, restart_requests = collector_factory(player_reply)
        async with asyncio.timeout(4):
            async with main.app.router.lifespan_context(main.app):
                await wait_for_collection(restarted, JADE)
        assert_collected_once(restart_requests, JADE)
        assert read_archive(archive_path, MATFIVES) == initial_archive
        assert read_archive(archive_path, JADE)[0] == 1

    asyncio.run(scenario())


def test_missing_player_does_not_interrupt_next_tag(collector_factory, archive_path, player_reply):
    choose_profile(archive_path, "Jade", JADE)

    def respond(request):
        if MATFIVES in request.url.path:
            return httpx.Response(404)
        return player_reply(request)

    collector, requests = collector_factory(respond)
    asyncio.run(_collect_cycle(collector, 600))

    assert collector.latest(MATFIVES).profile_not_found
    assert collector.latest(JADE).archive_count == 1
    assert_collected_once(requests, MATFIVES, JADE)


@pytest.mark.parametrize(("limited_route", "retry_after"), [("profile", "1"), ("battlelog", None)])
def test_rate_limit_delays_the_next_tag_and_archives_the_successful_route(
    collector_factory, archive_path, player_reply, limited_route, retry_after,
):
    choose_profile(archive_path, "Jade", JADE)
    interval = 0.1
    request_times = {}

    def respond(request):
        tag = request.url.path.split("/")[3]
        route = "battlelog" if request.url.path.endswith("/battlelog") else "profile"
        request_times[tag, route] = monotonic()
        if tag == MATFIVES and route == limited_route:
            headers = {"Retry-After": retry_after} if retry_after is not None else {}
            return httpx.Response(429, headers=headers)
        return player_reply(request)

    collector, requests = collector_factory(respond)
    assert asyncio.run(_collect_cycle(collector, interval)) == interval

    first_jade_request = min(request_times[JADE, "profile"], request_times[JADE, "battlelog"])
    assert first_jade_request - request_times[MATFIVES, limited_route] >= (float(retry_after or interval))
    result = collector.latest(MATFIVES)
    if limited_route == "profile":
        assert result.profile_error and result.archive_count == 1
    else:
        assert result.battles_error and result.trophy_progress.only_baseline
    assert collector.latest(JADE).archive_count == 1
    assert_collected_once(requests, MATFIVES, JADE)


def test_last_tag_rate_limit_delays_next_cycle_using_longest_retry_after(collector_factory, monkeypatch):
    now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(brawl_api, "datetime", FixedClock)

    def respond(request):
        retry_after = (
            format_datetime(now + timedelta(seconds=7), usegmt=True)
            if request.url.path.endswith("/battlelog") else "2"
        )
        return httpx.Response(429, headers={"Retry-After": retry_after})

    collector, requests = collector_factory(respond)
    assert asyncio.run(_collect_cycle(collector, 3)) == 7
    assert_collected_once(requests, MATFIVES)
