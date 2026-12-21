import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.collection import CollectionResult
from app.sqlite_backup import InvalidBackup, backup_database, prepare_restored_database, verify_database
from app.streaming import MODELS, checked_config
from test_admin_analytics import configure_umami, sign_in

STUDIO = "/admin/streaming"
TAG = "#2ABC123"
CONFIG = dict(model="trophies", layout="banner", align="center", motion="light", bar="dynamic",
              metric="trophies", caption="ROAD TO 54K", start=45000, target=54000, size=100,
              font=20, gap=12, border=1, radius=18, opacity=92, color="#ffca48", endColor="#ff7237",
              fields=["player", "trophies", "wins"], hours="4")


def setup_studio(client_factory, archive_path):
    client, calls = client_factory()
    sign_in(client, archive_path, "Orion")
    set_admin(archive_path, "Orion", enabled=True)
    profile = dict(tag=TAG, name="Orion", trophies=52140, rankedRankName="Masters I", rankedElo=9312,
                   icon={"id": 28000014}, brawlers=[{"prestigeLevel": 3}])
    client.app.state.collector._latest[TAG] = CollectionResult(profile=profile, fetched_at=datetime.now(timezone.utc))
    studio = client.get(STUDIO, params={"tag": TAG})
    assert studio.status_code == 200 and "Maîtres I" in studio.text
    if os.getenv("STUDIO_CAPTURE") == "1":
        out = Path(".pytest_cache")
        safe = re.sub(r'(data-csrf=|name="csrf_token" value=)"[^"]*"', r'\1""', studio.text)
        (out / "studio.html").write_text(safe, encoding="utf-8")
        (out / "source.html").write_text(client.get("/overlay").text, encoding="utf-8")
    fields = dict(action="issue", tag=TAG, config=json.dumps(CONFIG), csrf_token=studio.context["csrf_token"])
    return client, calls, fields


def state(client, token):
    return client.get("/overlay/state", headers={"Authorization": "Bearer " + token})


def test_studio_protection_and_no_navigation(client_factory, archive_path, monkeypatch):
    configure_umami(monkeypatch)
    client, calls = client_factory()
    for method in (client.get, client.post):
        assert method(STUDIO, follow_redirects=False).status_code == 303
    sign_in(client, archive_path, "Joueur")
    assert client.get(STUDIO).status_code == client.post(STUDIO).status_code == 403
    assert client.get("/overlay/state").status_code == 404
    assert client.post("/overlay/state").status_code == 405
    shell = client.get("/overlay")
    assert all(value not in shell.text for value in ("<nav", "<form", "<footer", "analytics", "Joueur", "/admin"))
    assert shell.headers["referrer-policy"] == "no-referrer"
    assert not calls


def test_config_and_rotation(client_factory, archive_path):
    admin, calls, form = setup_studio(client_factory, archive_path)
    assert STUDIO in admin.get("/admin").text
    guest = TestClient(main.app)
    for action in ("issue", "apply", "revoke"):
        assert admin.post(STUDIO, data=dict(form, action=action, csrf_token="")).status_code == 403
    assert admin.post(STUDIO, data=dict(form, tag="!!")).status_code == 422
    assert admin.post(STUDIO, data=dict(form, config="[]")).status_code == 422
    token = admin.post(STUDIO, data=form).json()["token"]
    assert re.fullmatch("[a-zA-Z0-9_-]{43}", token)
    response = state(guest, token)
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["profile"] == dict(name="Orion", trophies=52140,
                                              avatar="https://cdn.brawlify.com/profile-icons/regular/28000014.png")
    assert token not in response.text and "hours" not in response.text and "ROAD" not in response.text
    assert guest.post(STUDIO, data=form, follow_redirects=False).status_code == 303
    for model, fields in MODELS.items():
        new = dict(CONFIG, model=model, fields=fields[:6], caption="<script>alert(1)</script>")
        update = dict(form, config=json.dumps(new), action="apply")
        assert admin.post(STUDIO, data=update).json()["token"] is None
        assert state(guest, token).json()["config"]["model"] == model
        restored = admin.get(STUDIO)
        assert restored.context["settings"] == new and new["caption"] not in restored.text
        assert token not in restored.text
    assert admin.post(STUDIO, data=dict(update, tag="MISSING")).status_code == 403
    admin.app.state.collector._latest.clear()
    assert state(guest, token).json()["profile"]["trophies"] is None
    other = admin.post(STUDIO, data=form).json()["token"]
    assert state(guest, token).status_code == 404
    admin.post(STUDIO, data=dict(form, action="revoke"))
    assert state(guest, other).status_code == 404
    last = admin.post(STUDIO, data=form).json()["token"]
    set_admin(archive_path, "Orion", enabled=False)
    assert state(guest, last).status_code == 404
    set_admin(archive_path, "Orion", enabled=True)
    assert state(guest, last).status_code == 404
    assert not calls


@pytest.mark.parametrize("change", [
    {"opacity": 101}, {"size": True}, {"color": "url(x)"}, {"layout": "invalid"}, {"fields": []},
    {"fields": ["password"]}, {"hours": "12"}, {"model": "goal", "fields": ["goal"], "start": 54000},
    {"model": "goal", "fields": ["goal"], "target": None}, {"model": "mixed", "fields": MODELS["mixed"]},
])
def test_bad_options(change):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        checked_config(json.dumps(dict(CONFIG, **change)))
    assert exc.value.status_code == 422


def test_old_and_new_restore(client_factory, archive_path, tmp_path):
    admin, calls, form = setup_studio(client_factory, archive_path)
    save_battles(archive_path, TAG, [])
    old = tmp_path / "old.db"
    backup_database(archive_path, old)
    prepare_restored_database(old, quarantine=True)
    token = admin.post(STUDIO, data=form).json()["token"]
    for quarantine in (True, False):
        copy = tmp_path / f"copy-{quarantine}.db"
        backup_database(archive_path, copy)
        assert token.encode() not in copy.read_bytes()
        prepare_restored_database(copy, quarantine=quarantine)
        with sqlite3.connect(copy) as db:
            raw, secret = db.execute("SELECT config_json,token_hash FROM stream_overlays").fetchone()
            assert secret is None and json.loads(raw) == CONFIG
    with sqlite3.connect(copy) as db:
        db.execute("ALTER TABLE stream_overlays ADD COLUMN rogue TEXT")
    for mode in (True, False):
        with pytest.raises(InvalidBackup):
            verify_database(copy, quarantine=mode)
    assert state(admin, token).status_code == 200 and not calls
