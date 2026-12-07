import asyncio
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx

from app import main
from app.presentation import PARIS


def test_roster_reuses_home_profile_and_renders_zero_and_missing_values(client_factory, profile):
    profile["brawlers"].append({"name": "PIPER", "trophies": 0, "maxWinStreak": 0})
    client, requests = client_factory()
    home = client.get("/local/tableau-de-bord")
    assert home.status_code == 200
    assert '<a href="/local/brawlers">Mes brawlers</a>' in home.text
    assert len(requests) == 2

    roster = client.get("/local/brawlers")
    assert roster.status_code == 200
    assert roster.headers["cache-control"] == "no-store"
    assert '<a href="/local/tableau-de-bord">Retour au tableau de bord</a>' in roster.text
    assert '<option value="trophies" selected>' in roster.text
    assert '<ul class="roster-grid" role="list" aria-labelledby="page-title">' in roster.text
    assert roster.text.count('<li class="roster-card">') == 3
    assert "3 brawlers débloqués" in roster.text
    assert roster.text.index("<h2>Shelly</h2>") < roster.text.index("<h2>Spike</h2>") < roster.text.index("<h2>Polly</h2>")
    assert '<strong>0</strong> trophées' in roster.text
    assert '<dt>Série actuelle</dt><dd>0</dd>' in roster.text
    assert '<dt>Prestige</dt><dd><span class="muted">—</span></dd>' in roster.text
    assert 'aria-label="Voir la fiche de Polly"' not in roster.text

    assert client.get("/local/tableau-de-bord").status_code == 200
    assert len(requests) == 2


def test_roster_explains_when_the_configured_player_has_no_profile(client_factory, monkeypatch):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "#OTHER")

    response = client.get("/local/brawlers")
    assert response.status_code == 200
    assert "Aucun profil disponible" in response.text
    assert "« Actualiser »" in response.text
    assert "Shelly" not in response.text
    assert len(requests) == 2


def test_search_and_sort_render_progress_without_collecting_again(client_factory, archive_path, profile):
    profile["brawlers"].extend([
        {"id": 16000001, "name": "COLT", "trophies": 700, "prestigeLevel": 0},
        {"id": 16000008, "name": "NITA", "trophies": 12, "prestigeLevel": 1},
    ])
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200

    now = datetime.now(timezone.utc)
    first_shelly = now - timedelta(days=3)
    old_point = (now - timedelta(days=9)).isoformat(timespec="microseconds")
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.executemany(
            """
            INSERT INTO brawler_trophy_points (player_tag, brawler_id, recorded_at, trophies, prestige)
            VALUES ('#2ABC123', ?, ?, ?, ?)
            """,
            [
                (16000001, old_point, 676, 0),
                (16000000, first_shelly.isoformat(timespec="microseconds"), 800, 1),
                (16000008, old_point, 990, 0),
            ],
        )

    sorted_page = client.get("/local/brawlers", params={"sort": "progression"})
    assert sorted_page.status_code == 200
    assert '<option value="progression" selected>' in sorted_page.text
    assert sorted_page.text.index("Colt") < sorted_page.text.index("Shelly") < sorted_page.text.index("Nita")
    assert ">+24 trophées</strong>" in sorted_page.text
    assert ">0 trophées</strong>" in sorted_page.text
    assert f"depuis le {first_shelly.astimezone(PARIS):%d/%m/%Y}" in sorted_page.text
    assert "Suivi commencé" in sorted_page.text
    assert "Passage au prestige 1" in sorted_page.text
    assert "-978" not in sorted_page.text

    filtered = client.get("/local/brawlers", params={"q": "CoL", "sort": "progression"})
    assert filtered.status_code == 200
    assert "Colt" in filtered.text and "Shelly" not in filtered.text
    assert 'form="clear-roster-query"' in filtered.text
    assert '<input type="hidden" name="sort" value="progression">' in filtered.text

    no_match = client.get("/local/brawlers", params={"q": "introuvable"})
    assert "Aucun brawler ne correspond à ta recherche" in no_match.text

    invalid_sort = client.get("/local/brawlers", params={"sort": "invalide"})
    assert '<option value="trophies" selected>' in invalid_sort.text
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
                    home = await client.get("/local/tableau-de-bord")
                    assert "Collecte en cours" in home.text
                    request = asyncio.create_task(client.get("/local/brawlers"))
                    try:
                        await reading.wait()
                        assert not request.done()
                        assert len(routes) == 2
                    finally:
                        release.set()
                        roster = await request
                    assert roster.status_code == 200
                    assert "Shelly" in roster.text
                    assert "Spike" in roster.text

        assert sorted(routes) == [b"/v1/players/%232ABC123", b"/v1/players/%232ABC123/battlelog"]

    asyncio.run(scenario())
