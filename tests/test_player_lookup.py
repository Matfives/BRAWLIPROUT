import asyncio
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import collection, main
from app.config import Settings
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from app.skin_collection import SkinStatus, read_skin_collection, set_manual_skin
from conftest import TEST_TOKEN

OWNER, FRIEND = "#2ABC123", "#8FRIEND"
COLT, ROCKSTAR_COLT = 16000001, 29000002


@pytest.fixture
def lookup_profiles():
    return {
        OWNER: {"tag": OWNER, "name": "Jade", "trophies": 22100, "brawlers": [
            {"id": COLT, "name": "COLT", "trophies": 610, "prestigeLevel": 1, "skin": {"id": ROCKSTAR_COLT}},
        ]},
        FRIEND: {"tag": FRIEND, "name": "Sacha", "trophies": 32600, "brawlers": [
            {"id": COLT, "name": "COLT", "trophies": 870, "prestigeLevel": 0},
        ]},
    }


def _reply(request, profiles):
    player_tag = request.url.path.split("/")[3]
    profile = profiles.get(player_tag)
    if profile is None:
        return httpx.Response(404)
    if request.url.path.endswith("/battlelog"):
        return httpx.Response(200, json={"items": [{
            "battleTime": "20261205T143300.000Z",
            "event": {"mode": "brawlBall", "map": f"Arène de {profile['name']}"},
            "battle": {"type": "ranked", "trophyChange": 8, "result": "victory", "teams": [
                [{"tag": player_tag, "brawler": {"id": COLT, "name": "COLT"}}],
            ]},
        }]})
    return httpx.Response(200, json=profile)


@pytest.mark.parametrize("submitted_tag", ["  #8FrIeNd  ", "8friend"])
def test_search_without_a_default_player_opens_a_shareable_link(client_factory, lookup_profiles, monkeypatch, submitted_tag):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    client, requests = client_factory(lambda request: _reply(request, lookup_profiles))
    home = client.get("/")
    assert 'action="/joueurs"' in home.text and "Tag Brawl Stars" in home.text and "Rechercher" in home.text
    redirect = client.get("/joueurs", params={"tag": submitted_tag}, follow_redirects=False)
    assert redirect.status_code == 303 and redirect.headers["location"] == "/joueurs/8FRIEND"
    assert requests == []

    page = client.get(redirect.headers["location"])
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert "<h1>Sacha</h1>" in page.text and FRIEND in page.text and "32\u202f600" in page.text
    assert "Arène de Sacha" in page.text and "Jade" not in page.text
    assert "Premier relevé aujourd’hui" in page.text and "Pas encore de gain mesurable" in page.text
    assert "Suivi commencé" not in page.text
    assert 'href="/joueurs/8FRIEND/brawlers">Ses brawlers</a>' in page.text
    assert 'href="/joueurs/8FRIEND/trophees"' in page.text and "Évolution des trophées" in page.text
    assert 'href="/trophees"' not in page.text
    assert TEST_TOKEN not in page.text
    history = client.get("/joueurs/8FRIEND/trophees")
    assert history.status_code == 200 and history.context["history"].latest.trophies == 32600
    assert {request.url.raw_path for request in requests} == {
        b"/v1/players/%238FRIEND", b"/v1/players/%238FRIEND/battlelog",
    }
    assert all(request.headers["authorization"] == f"Bearer {TEST_TOKEN}" for request in requests)


def test_parallel_profiles_and_navigation_keep_their_own_tag(collector_factory, lookup_profiles, monkeypatch, archive_path):
    save_prestige_goal(archive_path, OWNER, COLT, "COLT", 1)
    set_manual_skin(archive_path, OWNER, ROCKSTAR_COLT, owned=True)

    async def scenario():
        both_started, release, joined = asyncio.Event(), asyncio.Event(), asyncio.Event()
        lookups = 0

        async def respond(request):
            if len(requests) == 4:
                both_started.set()
            await release.wait()
            return _reply(request, lookup_profiles)

        collector, requests = collector_factory(respond)
        collect_recent = collector.collect_recent

        async def observe(settings):
            nonlocal lookups
            lookups += 1
            if lookups == 3:
                joined.set()
            return await collect_recent(settings)

        monkeypatch.setattr(collector, "collect_recent", observe)
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            urls = [f"/joueurs/{tag[1:]}" for tag in (OWNER, FRIEND)]
            pending = [asyncio.create_task(client.get(url)) for url in urls]
            try:
                async with asyncio.timeout(4):
                    await both_started.wait()
                    pending.append(asyncio.create_task(client.get(urls[1] + "/brawlers")))
                    await joined.wait()
                    assert len(requests) == 4
            finally:
                release.set()
                responses = await asyncio.gather(*pending)

            owner_page, friend_page, friend_grid = responses
            assert "<h1>Jade</h1>" in owner_page.text and "Arène de Sacha" not in owner_page.text
            assert "<h1>Sacha</h1>" in friend_page.text and "Arène de Jade" not in friend_page.text
            assert "870</strong> trophées" in friend_grid.text and "610</strong> trophées" not in friend_grid.text

            before_week = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
            with closing(sqlite3.connect(archive_path)) as connection, connection:
                connection.executemany(
                    """
                    INSERT INTO brawler_trophy_points (player_tag, brawler_id, brawler_name, recorded_at, trophies, prestige)
                    VALUES (?, ?, 'COLT', ?, ?, ?)
                    """,
                    [(OWNER, COLT, before_week, 600, 1), (FRIEND, COLT, before_week, 850, 0)],
                )

            for url, tag, name, trophies, gain in zip(urls, (OWNER, FRIEND), ("Jade", "Sacha"), (610, 870), (10, 20)):
                page = await client.get(url)
                roster_url = f"{url}/brawlers"
                detail_path = f"{roster_url}/{COLT}"
                assert f'href="{detail_path}">Colt</a>' in page.text and f"+{gain} trophées" in page.text
                grid = await client.get(roster_url, params={"q": "col", "sort": "prestige", "tag": "IGNORED"})
                filters = "?q=col&sort=prestige"
                assert grid.text.count(f'method="get" action="{roster_url}"') == 2
                assert f'href="{detail_path}{filters.replace("&", "&amp;")}"' in grid.text
                assert f"{trophies}</strong> trophées" in grid.text
                assert f'href="{url}">Retour au profil</a>' in grid.text

                detail = await client.get(detail_path + filters)
                assert detail.status_code == 200 and tag in detail.text
                assert f"<dt>Trophées actuels</dt><dd>{trophies}</dd>" in detail.text
                assert f"Arène de {name}" in detail.text and "1 partie à trophées archivée" in detail.text
                assert f'href="{roster_url}{filters.replace("&", "&amp;")}">Retour aux brawlers</a>' in detail.text
                assert 'name="target_prestige"' not in detail.text and 'href="/skins' not in detail.text
                assert 'method="post"' not in detail.text and 'href="/objectifs' not in detail.text
                restored = await client.get(roster_url + filters)
                assert 'name="q" value="col"' in restored.text and '<option value="prestige" selected>' in restored.text
                assert f"{trophies}</strong> trophées" in restored.text

            locked = await client.get(urls[1] + "/brawlers/16000000")
            assert locked.status_code == 404 and "Brawler introuvable" in locked.text
            assert 'href="/skins' not in locked.text
            assert (await client.post(f"{urls[1]}/brawlers/{COLT}")).status_code == 405
            owner_detail = await client.get(f"/local/brawlers/{COLT}")
            assert 'method="post" action="/local/objectifs/16000001"' in owner_detail.text
            assert 'href="/local/skins?brawler=16000001">Voir les skins</a>' in owner_detail.text
            assert len(requests) == 4

    asyncio.run(scenario())
    assert not read_prestige_goals(archive_path, OWNER)[0].reached
    assert read_skin_collection(archive_path, OWNER) == {ROCKSTAR_COLT: SkinStatus(True, True)}


def test_direct_links_are_normalized_and_reuse_the_cache_until_it_expires(client_factory, lookup_profiles, monkeypatch):
    clock = 100.0
    monkeypatch.setattr(collection, "monotonic", lambda: clock)
    client, requests = client_factory(lambda request: _reply(request, lookup_profiles))
    response = client.get("/joueurs/8friend/brawlers?q=col&sort=prestige", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/joueurs/8FRIEND/brawlers?q=col&sort=prestige"
    assert requests == []
    assert client.get(response.headers["location"]).status_code == 200
    assert len(requests) == 2
    lookup_profiles[FRIEND]["trophies"] = 32700
    clock += collection.SEARCH_CACHE_SECONDS - 1
    assert "32\u202f600" in client.get("/joueurs/8FRIEND").text and len(requests) == 2
    clock += 2
    assert "32\u202f700" in client.get("/joueurs/8FRIEND").text and len(requests) == 4


def test_invalid_tag_is_rejected_without_using_the_api(client_factory):
    client, requests = client_factory()
    for path in ("/joueurs?tag=pas%20un%20tag", "/joueurs/invalide!"):
        page = client.get(path)
        assert page.status_code == 400 and "Tag du joueur invalide" in page.text
    assert requests == []


@pytest.mark.parametrize("api_status, page_status, message", [
    (404, 404, "Joueur introuvable"), (503, 503, "temporairement indisponible"),
])
def test_api_errors_have_distinct_messages_and_are_cached(client_factory, api_status, page_status, message, caplog):
    client, requests = client_factory(lambda request: httpx.Response(api_status, json={"message": TEST_TOKEN}))
    for _ in range(2):
        page = client.get("/joueurs/8FRIEND")
        assert page.status_code == page_status and message in page.text
        assert TEST_TOKEN not in page.text + caplog.text
    assert len(requests) == 2


def test_a_profile_for_another_tag_is_not_displayed_or_archived(client_factory, archive_path, lookup_profiles):
    client, _ = client_factory(lambda request: httpx.Response(200, json=lookup_profiles[OWNER]))
    page = client.get("/joueurs/8FRIEND")
    assert page.status_code == 503 and "ne correspond pas au tag demandé" in page.text
    assert "Jade" not in page.text and not archive_path.exists()


def test_search_alone_does_not_add_to_automatic_tracking(collector_factory, lookup_profiles, monkeypatch):
    monkeypatch.setenv("BRAWL_COLLECT_INTERVAL_SECONDS", "0.05")

    async def scenario():
        automatic = asyncio.Queue()
        collector, requests = collector_factory(lambda request: _reply(request, lookup_profiles))
        collect = collector.collect

        async def track(settings, origin, **kwargs):
            result = await collect(settings, origin, **kwargs)
            if origin == "automatique":
                automatic.put_nowait(settings.player_tag)
            return result

        monkeypatch.setattr(collector, "collect", track)
        async with asyncio.timeout(4):
            async with main.app.router.lifespan_context(main.app):
                assert await automatic.get() == OWNER
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://testserver") as client:
                    assert (await client.get("/joueurs/8FRIEND")).status_code == 200
                    assert await automatic.get() == OWNER
                    assert "Jade" in (await client.get("/local/tableau-de-bord")).text
                assert collector.latest(OWNER).profile["name"] == "Jade"
                assert collector.latest(FRIEND).profile["name"] == "Sacha"
        called_tags = Counter(request.url.path.split("/")[3] for request in requests)
        assert called_tags[OWNER] >= 4 and called_tags[FRIEND] == 2

    asyncio.run(scenario())


def test_automatic_collection_can_join_a_lookup_and_still_track_personal_progress(collector_factory, lookup_profiles, archive_path):
    save_prestige_goal(archive_path, OWNER, COLT, "COLT", 1)

    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()

        async def respond(request):
            started.set()
            await release.wait()
            return _reply(request, lookup_profiles)

        collector, requests = collector_factory(respond)
        async with asyncio.timeout(4):
            settings = Settings.load()
            initial = asyncio.create_task(collector.collect_recent(settings))
            await started.wait()
            joined = asyncio.create_task(collector.collect(settings, "automatique"))
            await asyncio.sleep(0)
            release.set()
            search, scheduled = await asyncio.gather(initial, joined)
            assert search is scheduled and len(requests) == 2

    asyncio.run(scenario())
    assert read_prestige_goals(archive_path, OWNER)[0].reached
    assert read_skin_collection(archive_path, OWNER) == {ROCKSTAR_COLT: SkinStatus(False, True)}
