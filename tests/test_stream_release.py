"""Contrôles de livraison sur bases temporaires et services simulés."""
import json
import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import stream_engine
from app.battle_archive import save_battles
from app.sqlite_backup import verify_database
from scripts import brawliprout_backup as backups, brawliprout_offsite as offsite
from scripts.offsite_s3_fixture import IDENTITY, certificate, serve_s3
from test_automated_backup import LocalSource, PLAN, WHEN, SimulatedDocker
from test_encrypted_backup import age_keys, sealed_bundle
from test_registration_pages import _complete, _csrf, _send
from test_stream_multi import Studio, User, lab, URL, CONFIG, state


def test_onboarding(client_factory, archive_path, registration_mailer, monkeypatch):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    client, calls = client_factory()
    s = Studio(client, archive_path)
    s.settings()
    member = TestClient(client.app, client=("192.0.2.27", 4444))
    assert "/inscription" in member.get(URL).text
    sent = _send(member)
    assert sent.status_code == 303
    page = member.get(sent.headers["location"])
    assert _complete(member, page, registration_mailer.messages[-1][1]).status_code == 303
    assert "Choisis un profil" in member.get(URL).text
    path = "/joueurs/2ABC123"
    profile = member.get(path)
    assert member.post(path+"/profil-principal", data={"csrf_token": _csrf(profile)}).status_code == 200
    user = User(member, None, None, "#2ABC123")
    token = user.act("issue").json()["token"]
    assert user.act("start").status_code == 200
    s.now += 65
    assert user.act("refresh").status_code == 200
    config = dict(CONFIG, model="goal", fields=["goal"], target=55555, caption="<b>Test</b>")
    assert user.act("apply", config=json.dumps(config)).status_code == 200
    assert user.act("stop").status_code == 200
    frozen = user.info()["rows"][0]
    assert frozen["reason"] == "stop" and frozen["state"]["success"]
    count = len(calls)
    assert state(client, token).json()["config"]["target"] == 55555
    assert len(calls) == count


def test_history_is_paged_and_scoped(lab):
    s, _ = lab
    s.settings(capacity=1)
    a, b = s.user(1), s.user(2)
    assert a.info()["available"] == 1
    with stream_engine.transaction(s.db) as db:
        db.executemany("INSERT INTO stream_sessions VALUES(NULL,?,?,?,?,?,'stop',NULL,'{}')",
                       [(u.id, u.tag, 1, 2, 2) for _ in range(31) for u in (a, b)])
    assert a.act("start").status_code == 200
    first = a.info()
    assert first["available"] == b.info()["available"] == 0
    assert len(first["rows"]) == 25
    def more(u, cursor):
        return u.client.get(URL+"/sessions", params={"history": True, "before": cursor})
    last = more(a, first["before"]).json()
    assert last["before"] is None and len(last["rows"]) == 7
    rows = first["rows"] + last["rows"]
    assert len({r["id"] for r in rows}) == 32 and all(r["player_tag"] == a.tag for r in rows)
    assert all(r["player_tag"] == b.tag for r in more(b, first["before"]).json()["rows"])
    assert more(b, 2**64).status_code == 422


def test_proxy_and_shared_network(lab, monkeypatch):
    s, calls = lab
    s.settings()
    a, b = s.user(1), s.user(2)
    one, two = [u.act("issue").json()["token"] for u in (a, b)]
    now = [90000]
    monkeypatch.setattr("app.streaming.monotonic", lambda: now[0])
    proxy = "172.31.240.2"
    app = ProxyHeadersMiddleware(s.admin.app, trusted_hosts=proxy)
    shared = TestClient(app, client=("192.0.2.34", 1234))
    forwarded = TestClient(app, client=(proxy, 1234))
    db_time = s.db.stat().st_mtime_ns
    for token in (one, two):
        response = state(shared, token)
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
    now[0] += 60
    for i in range(30):
        shared.headers["X-Forwarded-For"] = f"192.0.2.{i+1}"
        assert state(shared, "a"*43).status_code == 404
    assert state(shared, "b"*43).status_code == 429
    forwarded.headers["X-Forwarded-For"] = "192.0.2.34"
    assert state(forwarded, "b"*43).status_code == 429
    forwarded.headers["X-Forwarded-For"] = "192.0.2.35"
    assert state(forwarded, "b"*43).status_code == 404
    for _ in range(120):
        assert state(shared, one).status_code == 200
    assert state(shared, one).status_code == 429
    assert state(shared, two).status_code == 200
    assert s.db.stat().st_mtime_ns == db_time and not calls
    assert b.act("revoke").status_code == 200
    assert state(shared, two).status_code == 404


def test_reduce_quota_and_mode(lab):
    s, _ = lab
    s.settings()
    a, b = s.user(1), s.user(2)
    one, two = [u.act("issue").json()["token"] for u in (a, b)]
    assert a.act("start").status_code == 200
    s.now += 7300
    s.settings(hours=2)
    assert not s.engine.live and a.info()["quota"]["remaining"] == 0
    s.settings(hours=8)
    assert a.info()["quota"]["remaining"] == 28800-7300
    s.change(action="allow", account=a.id)
    s.settings(mode="beta")
    assert state(s.admin, one).status_code == 200
    assert state(s.admin, two).status_code == 404
    s.settings(mode="admin")
    s.settings()
    assert state(s.admin, one).status_code == 404
    assert state(s.admin, two).status_code == 404


def test_encrypted_multistream_recovery(lab, age_keys, tmp_path):
    s, _ = lab
    s.settings()
    users = [s.user(i+1) for i in range(3)]
    for u in users:
        u.act("issue")
        assert u.act("start").status_code == 200
    users[0].act("refresh")
    users[0].act("stop")
    users[0].act("revoke")
    save_battles(s.db, "#NORMAL", [])
    with stream_engine.transaction(s.db) as db:
        db.execute("INSERT INTO stream_quota VALUES(?,?,?)", (bytes(32), s.now-10, s.now))
        db.execute("INSERT INTO stream_quota VALUES(?,?,?)", (bytes(32), 1, 2))
        states = db.execute("SELECT id,state_json FROM stream_sessions ORDER BY id").fetchall()
        configs = db.execute("SELECT account_id,config_json FROM stream_overlays ORDER BY account_id").fetchall()
    key, recipient = age_keys[0]
    root = tmp_path / "archives"
    [plain] = backups.create_backup(root, "pre-deploy", PLAN, LocalSource(s.db), now=WHEN, age_recipient=recipient)
    sealed = sealed_bundle(root, plain)
    try:
        cert, server_key = certificate(tmp_path)
    except FileNotFoundError:
        pytest.skip("OpenSSL requis pour le serveur S3 de test.")
    with serve_s3(cert, server_key) as (server, endpoint):
        settings = offsite.Settings(endpoint, "test-region", "offsite-test", "brawliprout/tests",
                                    root / "encrypted", tmp_path / "state", None, 1, 2, 3)
        settings = replace(settings, ca_file=str(cert))
        with closing(offsite.create_client(settings, IDENTITY)) as sdk:
            assert offsite.send_pending(settings, sdk) == 0
        remote = tmp_path / "remote" / sealed.directory.name
        remote.mkdir(parents=True)
        for file in (sealed.archive, sealed.checksum):
            data, = [v for k, v in server.objects.items() if k.endswith("/"+file.name)]
            (remote/file.name).write_bytes(data)
    plain_copy = backups.recover_backup(remote/sealed.archive.name, key, tmp_path/"recover", reserve=1, timeout=15)
    for quarantine in (True, False):
        name = backups.restore_backup(root, plain_copy, SimulatedDocker(tmp_path), min_free_bytes=1, quarantine=quarantine)
        path = tmp_path / name / backups.SQLITE_NAME
        verify_database(path)
        stream_engine.recover(path)
        with closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("SELECT COUNT(*) FROM stream_sessions WHERE active=1").fetchone()[0] == 0
            assert db.execute("SELECT COUNT(*) FROM stream_sessions WHERE reason='restored'").fetchone()[0] == 2
            assert db.execute("SELECT COUNT(token_hash) FROM stream_overlays").fetchone()[0] == 0
            assert db.execute("SELECT COUNT(*) FROM stream_quota").fetchone()[0] == 1
            assert db.execute("SELECT id,state_json FROM stream_sessions ORDER BY id").fetchall() == states
            assert db.execute("SELECT account_id,config_json FROM stream_overlays ORDER BY account_id").fetchall() == configs
    assert len(s.engine.live) == 2


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("quarantine", [False, True])
def test_restore_legacy_streaming(lab, tmp_path, version, quarantine):
    from app.sqlite_backup import (SESSION_INDEX, SESSION_SCHEMA, STREAM_SCHEMA,
                                   backup_database, prepare_restored_database)
    s, _ = lab
    u = s.user(1)
    save_battles(s.db, u.tag, [])
    with stream_engine.transaction(s.db) as db:
        db.execute(STREAM_SCHEMA)
        db.execute("INSERT INTO stream_overlays VALUES(?,?,?,?)", (u.id, u.tag, json.dumps(CONFIG), "old"))
        if version == 2:
            db.execute(SESSION_SCHEMA)
            db.execute(SESSION_INDEX)
            db.execute("INSERT INTO stream_sessions VALUES(9,?,?,?,?,NULL,NULL,1,'{}')",
                       (u.id, u.tag, s.now, s.now+3600))
    dest = tmp_path / "restored.db"
    backup_database(s.db, dest)
    prepare_restored_database(dest, quarantine=quarantine)
    stream_engine.recover(dest)
    verify_database(dest)
    with closing(sqlite3.connect(dest)) as db:
        assert db.execute("SELECT config_json,token_hash FROM stream_overlays").fetchone() == (json.dumps(CONFIG), None)
        if version == 2:
            assert db.execute("SELECT id,reason,active FROM stream_sessions").fetchone() == (9, "restored", None)


def test_https_fixture_with_real_reader(archive_path, monkeypatch, client_factory):
    from scripts import https_test_fixture as fixture
    monkeypatch.setenv("BRAWL_DB_PATH", str(archive_path))
    client, calls = client_factory()
    fixture.seed_archive()
    fixture.check_archive()
    response = state(client, fixture.FIXTURE_BEARER)
    assert response.status_code == 200 and response.json()["config"]["caption"] == "TemoinHTTPSStudio"
    assert not calls
