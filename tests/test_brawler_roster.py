import asyncio

import httpx

from app import main


def test_roster_reuses_home_profile_and_renders_zero_and_missing_values(client_factory, profile):
    profile["brawlers"].append({"name": "PIPER", "trophies": 0, "maxWinStreak": 0})
    client, requests = client_factory()
    home = client.get("/")
    assert home.status_code == 200
    assert '<a href="/brawlers">Mes brawlers</a>' in home.text
    assert len(requests) == 2

    roster = client.get("/brawlers")
    assert roster.status_code == 200
    assert roster.headers["cache-control"] == "no-store"
    assert '<a href="/">Retour à l’accueil</a>' in roster.text
    assert 'aria-sort="descending"' in roster.text
    assert "3 brawlers débloqués" in roster.text
    assert roster.text.index("SHELLY") < roster.text.index("SPIKE") < roster.text.index("PIPER")
    assert "<td>0</td>" in roster.text
    assert '<td><span class="muted">—</span></td>' in roster.text

    assert client.get("/").status_code == 200
    assert len(requests) == 2


def test_roster_explains_when_the_configured_player_has_no_profile(client_factory, monkeypatch):
    client, requests = client_factory()
    assert client.get("/").status_code == 200
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "#OTHER")

    response = client.get("/brawlers")
    assert response.status_code == 200
    assert "Aucun profil disponible" in response.text
    assert "« Actualiser »" in response.text
    assert "SHELLY" not in response.text
    assert len(requests) == 2


def test_roster_joins_startup_collection_without_making_another_request(
    collector_factory, monkeypatch, profile, battlelog
):
    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        reading = asyncio.Event()
        routes = []

        async def respond(request):
            routes.append(request.url.raw_path)
            if len(routes) == 2:
                started.set()
            await release.wait()
            payload = battlelog if request.url.path.endswith("/battlelog") else profile
            return httpx.Response(200, json=payload)

        collector, _ = collector_factory(respond)
        profile_result = collector.profile_result

        async def observe_read(player_tag):
            reading.set()
            return await profile_result(player_tag)

        monkeypatch.setattr(collector, "profile_result", observe_read)
        async with asyncio.timeout(3):
            async with main.app.router.lifespan_context(main.app):
                await started.wait()
                transport = httpx.ASGITransport(app=main.app)
                async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                    home = await client.get("/")
                    assert "Collecte en cours" in home.text
                    request = asyncio.create_task(client.get("/brawlers"))
                    try:
                        await reading.wait()
                        assert not request.done()
                        assert len(routes) == 2
                    finally:
                        release.set()
                        roster = await request
                    assert roster.status_code == 200
                    assert "SHELLY" in roster.text
                    assert "SPIKE" in roster.text

        assert sorted(routes) == [b"/v1/players/%232ABC123", b"/v1/players/%232ABC123/battlelog"]

    asyncio.run(scenario())
