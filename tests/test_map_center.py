import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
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
    assert state["retry"] == NOW + (3300 if code == 429 else 1800)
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
