import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main, map_center as mc

NOW = int(datetime.fromisoformat("2026-10-25T01:00:00+00:00").timestamp())
ROW = {"startTime": "20261025T023000.000+02:00", "endTime": "20261025T023000.000+01:00",
       "event": {"mode": "gemGrab", "map": "Hard Rock Mine", "id": 15000007}}


def update(path, handler, now=NOW):
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return mc.refresh(path, client, "fake-token", now)


def ok(request):
    assert request.url.path == "/v1/events/rotation"
    return httpx.Response(200, json=[ROW, ROW])


def test_dst_and_expiration(tmp_path):
    path = tmp_path / "test.json"
    assert update(path, ok) == "updated"
    card, = mc.view(path, NOW)["cards"]
    assert card["start"] == "2026-10-25T00:30:00+00:00"
    assert card["end"] == "2026-10-25T01:30:00+00:00"
    assert mc.view(path, NOW - 1)["error"]
    assert card["preview"].image == 15000007
    assert not mc.view(path, NOW + 1800)["cards"]
    assert update(path, ok, NOW + 1800) == "error"
    assert mc.read_cache(path)["updated"] == NOW


def test_future_midnight(tmp_path):
    path = tmp_path / "test.json"
    row = dict(ROW, startTime="20261231T235959.000Z", endTime="20270101T000001.000Z")
    assert update(path, lambda _: httpx.Response(200, json=[row])) == "updated"
    assert mc.view(path, NOW)["cards"][0]["end"].startswith("2027-01-01")


@pytest.mark.parametrize("data", [[], {}, [None], [ROW] * 129, [dict(ROW, event={})],
                                  [dict(ROW, event=dict(ROW["event"], id=True))],
                                  [dict(ROW, endTime="20261025T023000")],
                                  [dict(ROW, endTime=ROW["startTime"])], [dict(ROW, startTime=None)]])
def test_bad_data(tmp_path, data):
    path = tmp_path / "test.json"
    assert update(path, lambda _: httpx.Response(200, json=data)) == "error"
    assert mc.view(path, NOW)["error"]
    assert not mc.view(path, NOW)["cards"]


@pytest.mark.parametrize("code", [403, 429, 503, "timeout", "oversize"])
def test_last_good(tmp_path, code):
    path = tmp_path / "test.json"
    assert update(path, ok) == "updated"

    def failure(request):
        if code == "timeout":
            raise httpx.ReadTimeout("secret")
        if code == "oversize":
            return httpx.Response(200, content=b"x" * (mc.MAX_BYTES + 1))
        return httpx.Response(code, headers={"Retry-After": "2400"}, text="secret")

    assert update(path, failure, NOW + 899) == "waiting"
    assert update(path, failure, NOW + 900) == "error"
    state = mc.read_cache(path)
    if code in (403, 429, 503):
        assert NOW + 3300 <= state["retry"] <= NOW + 3301
    else:
        assert state["retry"] == NOW + 1800
    assert state["updated"] == NOW and state["rows"]
    assert "secret" not in path.read_text() and "fake-token" not in path.read_text()


def test_single_writer(tmp_path):
    path = tmp_path / "test.json"
    entered, finish = Event(), Event()

    def hold(request):
        entered.set()
        assert finish.wait(5)
        return ok(request)

    with ThreadPoolExecutor() as pool:
        first = pool.submit(update, path, hold)
        assert entered.wait(5)
        assert update(path, ok) == "busy"
        assert not mc.read_cache(path)["rows"]
        finish.set()
        assert first.result() == "updated"


def test_killed_writer_releases_lock_without_removing_file(tmp_path):
    path = tmp_path / "test.json"
    assert update(path, ok) == "updated"
    before = path.read_bytes()
    child = """
import os
import sys
from pathlib import Path
from app.map_center import writer_lock
with writer_lock(Path(sys.argv[1])) as acquired:
    assert acquired
    print("ready", flush=True)
    sys.stdin.readline()
    os._exit(23)
"""
    with subprocess.Popen([sys.executable, "-c", child, str(path)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
        try:
            assert process.stdout.readline().strip() == "ready"
            guard = path.with_suffix(".guard")
            inode = guard.stat().st_ino
            for _ in range(3):
                assert update(path, ok, NOW + mc.TTL) == "busy"
                assert guard.stat().st_ino == inode
            assert path.read_bytes() == before
        finally:
            process.stdin.close()
    assert process.returncode == 23
    assert update(path, ok, NOW + mc.TTL) == "updated"
    assert guard.stat().st_ino == inode
    assert update(path, ok, NOW + mc.TTL) == "waiting"


def test_public_read_only(collector_factory, archive_path):
    _, requests = collector_factory()
    client = TestClient(main.app)
    path = mc.cache_path(archive_path)
    for payload in (None, b"broken", b"x" * (mc.MAX_BYTES + 1)):
        if payload:
            path.write_bytes(payload)
        response = client.get("/map-center?tag=PRIVATE&teammate=SECRET")
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        assert "PRIVATE" not in response.text and "SECRET" not in response.text
        assert ("Mise à jour impossible" in response.text) == bool(payload)
    assert client.post("/map-center").status_code == 405
    assert not requests and not archive_path.exists()


def test_account_data_never_enters_shared_snapshot(client_factory, archive_path):
    from app import accounts
    from app.account_pages import SESSION_COOKIE

    client, requests = client_factory()
    token = accounts.create_account(archive_path, "CamilleTest", "phrase-de-test-seulement")
    client.cookies.set(SESSION_COOKIE, token)
    assert accounts.save_primary_profile(archive_path, token, "#MATHIS", "Mathis")
    path = mc.cache_path(archive_path)
    assert update(path, ok) == "updated"
    before = path.read_bytes()
    signed = client.get("/map-center")
    assert signed.status_code == 200 and "CamilleTest" in signed.text
    visitor = TestClient(main.app).get("/map-center")
    for value in ("CamilleTest", "MATHIS", token):
        assert value not in visitor.text and value.encode() not in before
    assert path.read_bytes() == before and not requests


def test_attempt_is_reserved_even_when_process_dies_in_transport(tmp_path):
    path = tmp_path / "test.json"
    assert update(path, ok) == "updated"
    script = """
import os, sys
from pathlib import Path
import httpx
from app.map_center import refresh
client = httpx.Client(transport=httpx.MockTransport(lambda _: os._exit(23)))
refresh(Path(sys.argv[1]), client, "fixture", int(sys.argv[2]))
"""
    child = subprocess.run([sys.executable, "-c", script, str(path), str(NOW + mc.TTL)], timeout=15)
    assert child.returncode == 23
    assert mc.read_cache(path)["updated"] == NOW
    assert mc.read_cache(path)["error"]
    assert update(path, ok, NOW + mc.TTL + 1) == "waiting"
    future = dict(ROW, endTime="20261025T033000.000+01:00")
    assert update(path, lambda _: httpx.Response(200, json=[future]), NOW + 2 * mc.TTL) == "updated"


def test_disk_failure_does_not_spend_budget_before_reservation(tmp_path, monkeypatch):
    path = tmp_path / "test.json"
    assert update(path, ok) == "updated"
    before = path.read_bytes()

    def full(*args):
        raise OSError("disk full")

    monkeypatch.setattr(mc, "save_cache", full)
    assert update(path, lambda _: pytest.fail("unexpected request"), NOW + mc.TTL) == "disk_error"
    assert path.read_bytes() == before


def test_atomic_replace_failure_preserves_snapshot_and_reservation(tmp_path, monkeypatch):
    path = tmp_path / "test.json"
    assert update(path, ok) == "updated"

    def failure(request):
        def replace(self, target):
            raise OSError("permission denied")

        monkeypatch.setattr(type(path), "replace", replace)
        return ok(request)

    assert update(path, failure, NOW + mc.TTL) == "disk_error"
    assert mc.read_cache(path)["updated"] == NOW
    assert mc.read_cache(path)["error"]
    assert update(path, ok, NOW + mc.TTL) == "waiting"


def test_integrates_only_with_automatic_cycle(collector_factory, monkeypatch):
    import asyncio
    from app import collection

    collector, requests = collector_factory()
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    attempts = []

    def fixture_refresh(archive, token, pause):
        status = update(mc.cache_path(archive), lambda request: attempts.append(request.url.path) or ok(request))
        return status

    monkeypatch.setattr(collection, "refresh_automatically", fixture_refresh)
    asyncio.run(collection._collect_cycle(collector, 10))
    assert not attempts
    monkeypatch.setenv("BRAWL_MAP_CENTER_AUTO_ENABLED", "1")
    for _ in range(10):
        asyncio.run(collection._collect_cycle(collector, 10))
    assert attempts == ["/v1/events/rotation"]
    collector.resume_at = collector.timer() + 60
    monkeypatch.setattr(collection, "refresh_automatically", lambda *_: pytest.fail("shared cooldown ignored"))
    asyncio.run(collection._collect_cycle(collector, 10))
    assert not requests


def test_detail_identity_and_access(client_factory, archive_path, monkeypatch):
    from app import accounts
    from app.account_pages import SESSION_COOKIE

    client, requests = client_factory()
    now = int(datetime.now(timezone.utc).timestamp())

    def row(offset, end, key, mode, name, slot):
        return dict(startTime=datetime.fromtimestamp(now + offset, timezone.utc).isoformat(),
                    endTime=datetime.fromtimestamp(now + end, timezone.utc).isoformat(),
                    slotId=slot, event=dict(id=key, mode=mode, map=name))

    rows = [row(-900, -60, 15000007, "gemGrab", "Ancien nom", 1),
            row(-60, 900, 15000007, "gemGrab", "Même nom", 1),
            row(60, 900, 15000008, "gemGrab", "Même nom", 2),
            row(-90, -1, 15000007, "brawlBall", "Autre mode", 3),
            row(500, 900, None, "gemGrab", "Même nom", 4)]
    path = mc.cache_path(archive_path)
    assert update(path, lambda _: httpx.Response(200, json=rows), now) == "updated"
    before = path.read_bytes()
    target = "/map-center/cartes/gemGrab-15000007"

    def check_detail(response):
        assert response.status_code == 200 and "no-store" in response.headers["Cache-Control"]
        assert "Ancien nom" in response.text and "Expiré" in response.text
        assert "Autre mode" not in response.text and "15000008" not in response.text

    visitor = client.get(target + "?tag=PRIVATE")
    check_detail(visitor)
    assert "PRIVATE" not in visitor.text and "Historique classé" not in visitor.text
    for name in ("CamilleTest", "AlexTest"):
        token = accounts.create_account(archive_path, name, "phrase-de-test-seulement")
        client.cookies.set(SESSION_COOKIE, token)
        if name == "CamilleTest":
            assert accounts.save_primary_profile(archive_path, token, "#MATHIS", "Mathis")
        response = client.get(target)
        check_detail(response)
        assert ("Historique classé" in response.text) == (name == "CamilleTest")
        if name != "CamilleTest":
            assert "MATHIS" not in response.text and "CamilleTest" not in response.text
        if name == "CamilleTest":
            monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#MATHIS")
            assert "Historique classé" not in client.get(target).text
            monkeypatch.delenv("BRAWL_WITHDRAWN_TAGS")

    detail_keys = [mc.card_key(r) for r in mc.normalize(rows)]
    assert len(set(detail_keys)) == 4
    legacy = client.get("/map-center/cartes/" + detail_keys[-1])
    assert "Identifiant de carte indisponible" in legacy.text and "Ancien nom" not in legacy.text
    assert client.get("/map-center/cartes/brawlBall-15000007").status_code == 200
    assert client.get("/map-center/cartes/xxx").status_code == 404
    assert client.get("/map-center/cartes/" + "x" * 150).status_code == 404
    assert path.read_bytes() == before and not requests


def test_normal_budget_and_ignored_upstream_fields(tmp_path):
    path = tmp_path / "test.json"
    requests = []
    row = dict(ROW, endTime="20261231T235959.000Z", slotId=17, contact="private-fixture",
               event=dict(ROW["event"], nested={"token": "fake-token"}))

    def fixture(request):
        requests.append(request)
        return httpx.Response(200, json=[row])

    for offset in range(0, 3600, 30):
        update(path, fixture, NOW + offset)
    assert len(requests) == 4
    card, = mc.view(path, NOW + 3599)["cards"]
    assert card["slot"] == 17
    assert b"private-fixture" not in path.read_bytes() and b"fake-token" not in path.read_bytes()


def test_optional_mode_id_legacy_identity():
    row = dict(ROW, event=dict(ROW["event"], id=None))
    old, = mc.normalize([row])
    new, = mc.normalize([dict(row, event=dict(row["event"], modeId=42))])
    assert new["event"]["modeId"] == 42
    assert mc.card_key(old) == mc.card_key(new)
    assert mc.normalize([old, new, old]) == [new]
    for value in (None, True, -1, 2**31, "unknown", {"secret": 3}):
        assert mc.normalize([dict(row, event=dict(row["event"], modeId=value))]) == [old]


def test_rotation_429_blocks_other_routes_and_restarts(collector_factory, archive_path, caplog):
    import asyncio
    from app.brawl_api import BrawlAPIError
    from app.config import Settings

    collector, calls = collector_factory()
    path = mc.cache_path(archive_path)
    assert update(path, lambda _: httpx.Response(429, headers={"Retry-After": "75"}, text="secret")) == "error"
    assert 70 < collector.cooldown <= 75
    assert mc.read_cache(path)["retry"] == NOW + 900
    for origin in ("automatique", "streaming", "recherche", "manuelle"):
        result = asyncio.run(collector.collect(Settings("fixture", "#ABC"), origin))
        assert result.retry_after > 0
    assert not calls
    restarted, calls = collector_factory()
    with pytest.raises(BrawlAPIError):
        asyncio.run(restarted.clubs.fetch("#ABC"))
    assert not calls and 70 < restarted.cooldown <= 75
    assert "secret" not in caplog.text and "fake-token" not in caplog.text


@pytest.mark.parametrize("route", ["club", "profil", "journal"])
def test_other_429_blocks_rotations(collector_factory, archive_path, route):
    import asyncio
    from app.brawl_api import BrawlAPIError
    from app.config import Settings

    def reply(request):
        target = request.url.path
        limited = route == ("club" if "/clubs/" in target else "journal" if target.endswith("battlelog") else "profil")
        if limited:
            return httpx.Response(429, headers={"Retry-After": "1500"})
        return httpx.Response(503)

    collector, calls = collector_factory(reply)
    if route == "club":
        with pytest.raises(BrawlAPIError):
            asyncio.run(collector.clubs.fetch("#ABC"))
    else:
        asyncio.run(collector.collect(Settings("fixture", "#ABC"), "automatique"))
    assert calls and collector.cooldown > 1490
    assert update(mc.cache_path(archive_path), lambda _: pytest.fail("rotation during pause")) == "waiting"


def test_concurrent_retry_after_and_disk_failure(tmp_path, monkeypatch):
    from app.api_pause import ApiPause
    path = tmp_path / "test.pause"
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda s: ApiPause(path).defer(s), [60, 120, 10, 5]))
    pause = ApiPause(path)
    assert 110 < pause.remaining() <= 120

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(type(path), "replace", fail)
    pause.defer(900)
    assert pause.remaining() > 899
    assert 110 < ApiPause(path).remaining() <= 120


def test_skip_rotation_if_player_or_club_busy(collector_factory, monkeypatch):
    import asyncio
    from app import collection

    collector, calls = collector_factory()
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    monkeypatch.setenv("BRAWL_MAP_CENTER_AUTO_ENABLED", "1")
    monkeypatch.setattr(collection, "refresh_automatically", lambda *_: pytest.fail("occupied"))

    async def simulate():
        async with collector.clubs.lock:
            await collection._collect_cycle(collector, 10)
        collector._in_flight["#ABC"] = asyncio.current_task()
        try:
            await collection._collect_cycle(collector, 10)
        finally:
            collector._in_flight.clear()

    asyncio.run(simulate())
    assert not calls
