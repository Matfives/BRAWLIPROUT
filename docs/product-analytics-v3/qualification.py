"""Qualification ASGI en mémoire, avec les fixtures isolées de tests/conftest.py."""
import asyncio
import time
from datetime import datetime, timedelta, timezone

import httpx

from app.battle_archive import save_battles
from app.dashboard import Dashboard
from app.play_sessions import KEY, report
from test_account_pages import _csrf, _enter, _reply, _set_primary, FRIEND, MATHIS
from recette import TAG, sample


def test_private_scope(client_factory, archive_path, monkeypatch):
    client, calls = client_factory(_reply)
    start = datetime.now(timezone.utc) - timedelta(days=2)
    key = start.strftime(KEY)
    second = (start + timedelta(minutes=90)).strftime(KEY)
    detail = "/sessions-jeu/" + key
    pair = detail + "?compare=" + second
    export = detail + "/resume"
    save_battles(archive_path, TAG, [sample(start, i) for i in range(24)])
    for path in (detail, pair, export):
        assert client.get(path, follow_redirects=False).status_code == 303
    _enter(client, "Orion")
    _set_primary(client, MATHIS)
    before = len(calls)
    for path in ("/sessions-jeu", detail, pair):
        page = client.get(path)
        assert page.status_code == 200 and "Archives partielles" in page.text
        assert "no-store" in page.headers["cache-control"]
    assert client.get(export + "?tag=8JADE").json() == client.get(export).json()
    assert "Jade" in client.get(pair).text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#8JADE")
    assert "Jade" not in client.get(pair).text
    assert "8JADE" not in client.get(export).text
    monkeypatch.delenv("BRAWL_WITHDRAWN_TAGS")
    assert len(calls) == before
    _set_primary(client, FRIEND)
    for path in (detail, pair, export):
        assert client.get(path, params={"tag": "MATHIS", "compare": second} if path == pair
                          else {"tag": "MATHIS"}, follow_redirects=False).status_code == 404
    # Collision volontaire d'horodatages. Seules les données du nouveau profil sont accessibles.
    item = sample(start, 0)
    item["battle"].update(result="defeat", trophyChange=-5, teams=[])
    save_battles(archive_path, "#8JADE", [item])
    stale = client.get(export, headers={"X-BST-Profile": TAG})
    assert stale.status_code == 409 and "no-store" in stale.headers["cache-control"]
    result = client.get(export).json()
    assert result["wins"] == 0 and result["losses"] == 1 and result["trophies"] == -5
    assert client.get(pair).status_code == 404
    client.post("/deconnexion", data={"csrf_token": _csrf(client.get("/"))})
    assert client.get(export, follow_redirects=False).status_code == 303


def test_dashboard_parity(archive_path):
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=2)
    save_battles(archive_path, TAG, [sample(start, i) for i in range(192)])
    board = Dashboard()
    board.read(archive_path, TAG, {}, window=(now - timedelta(days=7), now))
    result = report(archive_path, TAG, days=7, now=now)["trends"]["total"]
    assert result == board.results and result.total == 192
    print("V2.1 / V3", result, result.winrate)


def test_period_boundary_is_explicit(archive_path):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=7)
    start = cutoff - timedelta(minutes=2)
    save_battles(archive_path, TAG, [sample(start, i) for i in range(2)])
    board = Dashboard()
    board.read(archive_path, TAG, {}, window=(cutoff, now))
    current = report(archive_path, TAG, days=7, now=now)
    # Le tableau compte les parties, le filtre V3 retient les sessions entières.
    assert board.results.total == 1
    assert len(current["sessions"]) == 1 and current["trends"]["total"].total == 2


def test_load(client_factory, archive_path):
    client, calls = client_factory(_reply)
    _enter(client, "Orion")
    _set_primary(client, MATHIS)
    start = datetime.now(timezone.utc) - timedelta(days=270)
    for begin in range(0, 50000, 1000):
        save_battles(archive_path, TAG, [sample(start, i) for i in range(begin, begin + 1000)])
    before = len(calls)

    async def run():
        transport = httpx.ASGITransport(app=client.app, client=("192.0.2.1", 50000))
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                     cookies=client.cookies) as http:
            async def timed(route):
                begin = time.perf_counter()
                response = await http.get(route)
                return response.status_code, round(time.perf_counter() - begin, 3)

            route = "/sessions-jeu?days=0"
            isolated = await timed(route)
            print("Isolated", isolated, flush=True)
            assert isolated[0] == 200
            tasks = [asyncio.create_task(timed(route)) for _ in range(4)]
            lag = []
            for _ in range(10):
                begin = time.perf_counter()
                await asyncio.sleep(.05)
                lag.append(time.perf_counter() - begin - .05)
            probe = await timed("/static/play-sessions.css")
            overlap = any(not task.done() for task in tasks)
            detail = await timed("/sessions-jeu/" + start.strftime(KEY))
            print("Detail", detail, "during burst", overlap, flush=True)
            assert detail[0] == 200
            burst = await asyncio.gather(*tasks)
            print("Burst", burst, "probe", probe, "max lag", round(max(lag), 3), flush=True)
            assert probe[0] == 200
            assert sorted(status for status, _ in burst) == [200, 503, 503, 503]
            ordinary = "/sessions-jeu?days=30"
            waves = await asyncio.gather(*(timed(ordinary) for _ in range(8)))
            print("30d", waves, flush=True)
            assert all(code in (200, 503) for code, _ in waves)
            assert any(code == 200 for code, _ in waves)
            assert (await timed(ordinary))[0] == 200

    asyncio.run(run())
    assert len(calls) == before


def test_collector_during_history(client_factory, archive_path):
    """Mesurer la contention sur la même base sans démarrer le planificateur."""
    from app.config import Settings
    from app.sqlite_backup import open_read_only
    from contextlib import closing

    recent = datetime.now(timezone.utc) - timedelta(hours=2)
    batch = []

    def fixture(request):
        if request.url.path.endswith("/battlelog") and batch:
            return httpx.Response(200, json={"items": batch})
        return _reply(request)

    client, calls = client_factory(fixture)
    _enter(client, "Orion")
    _set_primary(client, MATHIS)
    start = recent - timedelta(days=270)
    for begin in range(0, 50000, 1000):
        save_battles(archive_path, TAG, [sample(start, i) for i in range(begin, begin + 1000)])

    async def collect(index):
        batch[:] = [sample(recent, index)]
        begin = time.perf_counter()
        result = await client.app.state.collector.collect(
            Settings("synthetic", TAG), "automatique", update_legacy=False)
        elapsed = round(time.perf_counter() - begin, 3)
        print("Collector", index, elapsed, result.complete, result.inserted, flush=True)
        assert result.complete and result.inserted == 1
        return result.archive_count

    async def run():
        transport = httpx.ASGITransport(app=client.app, client=("192.0.2.1", 50000))
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                     cookies=client.cookies) as http:
            async def visit(path):
                begin = time.perf_counter()
                response = await http.get(path)
                print("Page", path, response.status_code, round(time.perf_counter()-begin, 3), flush=True)
                assert response.status_code == 200

            first = await collect(0)
            history = asyncio.create_task(visit("/sessions-jeu?days=0"))
            await asyncio.sleep(.15)
            assert not history.done()
            second, *_ = await asyncio.gather(collect(1), visit("/"), visit("/tableau-de-bord"), history)
            assert second == first + 1
            third = await collect(2)
            with closing(open_read_only(archive_path)) as db:
                assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                assert db.execute("SELECT COUNT(*) FROM battles WHERE player_tag=?", (TAG,)).fetchone()[0] == third == first + 2

    before = len(calls)
    asyncio.run(run())
    assert len(calls) == before + 6
