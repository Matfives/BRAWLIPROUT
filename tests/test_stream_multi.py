import asyncio
import json
import os
import re
import sqlite3
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import accounts, stream_engine, stream_policy
from app.account_deletion import AccountDeletion, _erase_account
from app.account_security import _session_credentials
from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.config import Settings
from app.email_verification import migrate_email_verification
from app.sqlite_backup import (SESSION_SCHEMA, SESSION_INDEX, InvalidBackup, backup_database,
                               prepare_restored_database, verify_database)
from test_admin_analytics import sign_in
from test_streaming import CONFIG, TAG, state

ADMIN = "/admin/streaming/pilotage"
URL = "/streaming"


def save_capture(response, name):
    if os.getenv("STUDIO_CAPTURE") == "1":
        html = re.sub(r'(data-csrf=|name="(?:csrf_token|generation)" value=)"[^"]*"', r'\1""', response.text)
        Path(".pytest_cache", name + ".html").write_text(html, encoding="utf-8")


class Studio:
    def __init__(self, client, path):
        self.db = path
        self.admin = client
        sign_in(client, path, "Orion")
        set_admin(path, "Orion", enabled=True)
        migrate_email_verification(path)
        self.csrf = client.get(ADMIN).context["csrf"]
        self.engine = client.app.state.collector.streaming
        self.now = int(time.time())
        self.engine.collector.timer = self.engine.clock = lambda: self.now

    def change(self, **fields):
        form = dict(csrf_token=self.csrf, confirm="yes")
        form.update(fields)
        return self.admin.post(ADMIN, data=form, follow_redirects=False)

    def settings(self, mode="verified", capacity=10, hours=8, interval=60):
        assert self.change(mode=mode, capacity=capacity, hours=hours, interval_s=interval).status_code == 303

    def user(self, index, tag=None, verified=True):
        name = f"Nova{index}"
        client = TestClient(self.admin.app)
        token = sign_in(client, self.db, name)
        user = accounts.read_account(self.db, token)
        if verified:
            email = f"nova{index}@example.test"
            with sqlite3.connect(self.db) as db:
                db.execute("UPDATE brawliprout_accounts SET email=?,email_key=?,email_verified_at=1 WHERE id=?",
                           (email, email, user.id))
        tag = tag if tag is not None else f"#NOVA{index}"
        if tag:
            assert accounts.save_primary_profile(self.db, token, tag, name)
        return User(client, user.id, token, tag)


class User:
    def __init__(self, client, uid, token, tag):
        self.client, self.id, self.token, self.tag = client, uid, token, tag

    def form(self, action, **opts):
        config = dict(CONFIG, model="mixed", fields=["player", "trophies", "wins", "elo", "goal"],
                      caption="Objectif " + self.tag)
        data = dict(action=action, csrf_token=self.client.get(URL).context["csrf_token"],
                    tag=self.tag, config=json.dumps(config))
        if action in ("stop", "extend", "refresh", "reset"):
            data["generation"] = self.info()["rows"][0]["state"]["generation"]
        return dict(data, **opts)

    def act(self, action, **opts):
        return self.client.post(URL, data=self.form(action, **opts))

    def info(self):
        return self.client.get(URL + "/sessions?history=true").json()


@pytest.fixture
def lab(client_factory, archive_path, profile):
    from collections import Counter
    counts = Counter()

    def reply(request):
        tag = request.url.path.split("/")[3]
        if request.url.path.endswith("battlelog"):
            return httpx.Response(200, json={"items": []})
        counts[tag] += 1
        values = dict(profile, tag=tag, name=tag[1:].title(), trophies=52100+counts[tag]*20,
                      rankedRankName="Masters I", rankedElo=9312, icon={"id": 28000014})
        return httpx.Response(200, json=values)

    client, calls = client_factory(reply)
    return Studio(client, archive_path), calls


def test_access(lab):
    s, calls = lab
    guest = TestClient(s.admin.app)
    assert "Connecte-toi" in guest.get(URL).text
    assert guest.get(URL + "/sessions").status_code == 403
    assert "Vérifie ton adresse" in s.user(3, verified=False).client.get(URL).text
    assert "Choisis un profil" in s.user(4, "").client.get(URL).text
    a, b = s.user(1), s.user(2)
    assert "accès limité" in a.client.get(URL).text
    assert a.client.get(ADMIN).status_code == 403
    assert s.change(action="off", csrf_token="bad").status_code == 403
    assert s.change(action="off", confirm="no").status_code == 422
    s.settings(mode="beta")
    assert s.change(action="allow", account=a.id).status_code == 303
    assert "accès limité" in b.client.get(URL).text
    assert a.act("issue", tag=b.tag).status_code == 403
    token = a.act("issue").json()["token"]
    assert a.act("start").status_code == 200
    assert state(guest, token).status_code == 200
    s.change(action="remove", account=a.id)
    assert state(guest, token).status_code == 404
    s.settings()
    assert a.info()["rows"][0]["reason"] == "revoked"
    assert not calls


def test_isolation_and_actions(lab):
    s, calls = lab
    s.settings()
    a, b = s.user(1), s.user(2)
    one, two = [u.act("issue").json()["token"] for u in (a, b)]
    assert a.act("start").status_code == b.act("start").status_code == 200
    assert a.act("stop", generation=b.info()["rows"][0]["state"]["generation"]).status_code == 409
    assert a.act("apply", tag=b.tag).status_code == 409
    assert a.act("apply", config=json.dumps(CONFIG)).status_code == 200
    payload = state(a.client, two).json()
    assert payload["config"]["caption"] == "Objectif " + b.tag and "account_id" not in payload
    assert len(b.info()["rows"]) == 1
    assert b.client.get(URL + "/sessions", params={"tag": b.tag}).status_code == 200
    assert a.act("revoke").status_code == 200
    assert state(a.client, one).status_code == 404 and state(b.client, two).status_code == 200
    s.settings(capacity=1, interval=120)
    assert len(s.engine.live) == 2 and s.engine.interval == 120
    assert s.user(3).act("start").status_code == 409
    s.change(action="suspend", account=a.id)
    assert a.client.get(URL + "/sessions").status_code == 403 and list(s.engine.live) == [b.tag]
    s.change(action="restore", account=a.id)
    assert a.info()["rows"][0]["reason"] == "revoked"
    row = b.info()["rows"][0]
    assert s.change(action="stop", id=row["id"], generation=row["state"]["generation"]).status_code == 303
    assert not s.engine.live
    s.settings()
    assert b.act("start").status_code == a.act("start").status_code == 200
    s.change(action="off")
    assert not s.engine.live and state(a.client, two).status_code == 404
    assert "désactivé" in a.client.get(URL).text and s.admin.get(ADMIN).status_code == 200
    assert not calls


def test_concurrent_tags(lab):
    s, _ = lab
    s.settings(capacity=2)
    a, b, c, d = s.user(1), s.user(2, "#NOVA1"), s.user(3), s.user(4)
    async def concurrent(users):
        async def submit(u, data):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=s.admin.app),
                                         base_url="http://testserver", cookies=u.client.cookies) as client:
                return (await client.post(URL, data=data)).status_code
        return sorted(await asyncio.gather(*(submit(u, u.form("start")) for u in users)))
    async def run():
        assert await concurrent([a, a, b]) == [200, 409, 409]
        assert await concurrent([c, d]) == [200, 409]
    asyncio.run(run())
    assert len(s.engine.live) == 2


def test_rolling_reset_deletion(lab):
    s, _ = lab
    s.settings(hours=2)
    a = s.user(1)
    assert a.act("start").status_code == 200
    start = s.now
    assert a.info()["rows"][0]["expires_at"] == start+7200
    s.now += 3600
    assert a.act("extend").status_code == 409
    assert a.act("reset", confirm="yes").status_code == 200
    assert a.info()["quota"]["remaining"] == 3600
    s.now += 1800
    with AccountDeletion(s.db, clock=lambda: s.now)._transaction() as (db, _):
        _erase_account(db, _session_credentials(db, a.token, int(time.time())), s.now)
    a, b = s.user(1, "#CHANGED"), s.user(2, "#NOVA1")
    assert a.info()["quota"]["remaining"] == b.info()["quota"]["remaining"] == 1800
    assert not a.info()["rows"]
    assert b.act("start").status_code == 200
    s.now += 1800
    asyncio.run(s.engine.tick())
    assert b.info()["quota"]["remaining"] == 0
    assert b.act("start").status_code == 409
    s.now = start+86400+600
    assert b.info()["quota"]["remaining"] == 600
    s.now += 7200
    asyncio.run(s.engine.tick())
    with sqlite3.connect(s.db) as db:
        assert not db.execute("SELECT * FROM stream_quota").fetchall()


def test_primary_and_eligibility(lab):
    s, _ = lab
    s.settings()
    u = s.user(1)
    token = u.act("issue").json()["token"]
    u.act("start")
    preview = accounts.replacement_preview(s.db, u.token, accounts.read_account(s.db, u.token), "#OTHER")
    assert accounts.save_primary_profile(s.db, u.token, "#OTHER", "Test", expected_tag=u.tag,
                                        stream_confirm=preview["proof"])
    assert state(u.client, token).status_code == 404
    assert u.info()["rows"][0]["reason"] == "revoked"
    u.tag = "#OTHER"
    token = u.act("issue").json()["token"]
    u.act("start")
    with sqlite3.connect(s.db) as db:
        db.execute("UPDATE brawliprout_accounts SET email_verified_at=NULL WHERE id=?", (u.id,))
    assert state(u.client, token).status_code == 404
    asyncio.run(s.engine.tick())
    assert not s.engine.live


@pytest.mark.parametrize("count", [1, 5, 10])
def test_load(lab, count):
    s, calls = lab
    s.settings()
    users = [s.user(i) for i in range(1, count+1)]
    tokens = [u.act("issue").json()["token"] for u in users]
    for user in users:
        assert user.act("start").status_code == 200
    if count == 10:
        assert s.user(11).act("start").status_code == 409
    c = s.engine.collector
    async def simulate():
        for minute in range(2):
            for i in range(count):
                await s.engine.tick()
                await asyncio.gather(*c._in_flight.values())
                s.now += 1
            if minute == 0:
                for other in ("#JADE", "#LILY"):
                    await c.collect(Settings("test", other), "automatique")
            s.now += 60-count
    asyncio.run(simulate())
    assert len(calls) == count*4+4
    assert all(u.info()["rows"][0]["state"]["values"]["gain"] == 20 for u in users)
    for token in tokens:
        for reader in (TestClient(s.admin.app), TestClient(s.admin.app)):
            assert state(reader, token).status_code == 200
    assert len(calls) == count*4+4
    totals = {k: sum(row["total"] for row in c.metrics.api_summary(24) if row["origin"] == k)
              for k in ("streaming","automatique","manuelle")}
    assert totals == dict(streaming=4*count, automatique=4, manuelle=0)
    if count == 5:
        save_capture(s.admin.get(ADMIN), "multi-admin")
        save_capture(users[0].client.get(URL), "multi-user")
        if os.getenv("STUDIO_CAPTURE") == "1":
            data = users[0].info()
            for row in data["rows"]:
                row["state"]["generation"] = "demo"
            Path(".pytest_cache/multi.json").write_text(json.dumps(data))
    stream_engine.recover(s.db)
    assert all(u.info()["rows"][0]["reason"] == "interrupted" for u in users)


def test_manual_and_limits(lab):
    s, calls = lab
    s.settings(interval=120)
    a, b = s.user(1), s.user(2)
    for u in (a, b):
        u.act("start")
    a.act("refresh")
    s.now += 12
    a.act("refresh")
    c = s.engine.collector
    asyncio.run(c.collect(Settings("test", a.tag), "manuelle"))
    asyncio.run(c.collect_recent(Settings("test", a.tag)))
    assert len(calls) == 2
    s.now += 48
    a.act("refresh")
    assert len(calls) == 4
    c.resume_at = s.now+140
    b.act("refresh")
    asyncio.run(s.engine.tick())
    assert len(calls) == 4


def test_migration(lab, tmp_path):
    s, _ = lab
    save_battles(s.db, TAG, [])
    with sqlite3.connect(s.db) as db:
        db.execute(SESSION_SCHEMA)
        db.execute(SESSION_INDEX)
        db.execute("INSERT INTO stream_sessions VALUES(9,1,?,1,100,80,'stop',NULL,'{}')", (TAG,))
    verify_database(s.db, quarantine=True)
    stream_engine.recover(s.db)
    with sqlite3.connect(s.db) as db:
        assert db.execute("SELECT * FROM stream_sessions").fetchone() == (9,1,TAG,1,100,80,"stop",None,"{}")
    s.settings()
    for i in (1, 2):
        s.user(i).act("start")
    for mode in (False, True):
        dest = tmp_path / f"multi-{mode}.db"
        backup_database(s.db, dest)
        prepare_restored_database(dest, quarantine=mode)
        with sqlite3.connect(dest) as db:
            assert db.execute("SELECT count(*) FROM stream_sessions WHERE reason='restored'").fetchone() == (2,)
            db.execute("DROP INDEX stream_active_tag")
        with pytest.raises(InvalidBackup):
            verify_database(dest, quarantine=mode)


def test_shared_retry_and_obs_throttle(client_factory, archive_path):
    def limited(request):
        return httpx.Response(429, headers={"Retry-After": "180"})

    client, calls = client_factory(limited)
    s = Studio(client, archive_path)
    s.settings()
    a, b = s.user(1), s.user(2)
    a.act("start")
    b.act("start")
    a.act("refresh")
    assert s.engine.collector.cooldown == 180
    s.now += 130
    b.act("refresh")
    asyncio.run(s.engine.tick())
    assert len(calls) == 2 and b.info()["pause"] == 50
    s.now += 51
    b.act("refresh")
    assert len(calls) == 4
    reader = TestClient(client.app, client=("192.0.2.78", 50000))
    for _ in range(61):
        if state(reader, "x"*43).status_code == 429:
            break
    else:
        pytest.fail("Absence de limitation OBS")
    assert len(calls) == 4


def test_quota_backup_and_capacity_admin(lab, tmp_path):
    s, _ = lab
    s.settings(capacity=1)
    a, b = s.user(1), s.user(2)
    a.act("start")
    admin_form = dict(action="start", tag=b.tag, config=json.dumps(CONFIG),
                      csrf_token=s.admin.get(URL).context["csrf_token"])
    assert s.admin.post(URL, data=admin_form).status_code == 409
    s.now += 3600
    with AccountDeletion(s.db, clock=lambda: s.now)._transaction() as (db, now):
        _erase_account(db, _session_credentials(db, a.token, int(time.time())), now)
    save_battles(s.db, TAG, [])
    for quarantine in (False, True):
        dest = tmp_path / f"retained-{quarantine}.db"
        backup_database(s.db, dest)
        prepare_restored_database(dest, quarantine=quarantine)
        with sqlite3.connect(dest) as db:
            assert stream_policy.quota(db, b.id, a.tag, s.now)["used"]["tag"] == 3600
            assert db.execute("SELECT COUNT(*) FROM stream_quota").fetchone()[0] == 2
            assert db.execute("SELECT capacity FROM stream_settings").fetchone()[0] == 1


def test_migration_rollback(lab):
    s, _ = lab
    with sqlite3.connect(s.db) as db:
        db.execute(SESSION_SCHEMA)
        db.execute(SESSION_INDEX)
        db.execute("INSERT INTO stream_sessions VALUES(42,123456,?,1,100,80,'stop',NULL,'{}')", (TAG,))
    with pytest.raises(sqlite3.IntegrityError):
        stream_engine.recover(s.db)
    with sqlite3.connect(s.db) as db:
        assert stream_policy.stream_version(db) == 2
        assert db.execute("SELECT id FROM stream_sessions").fetchall() == [(42,)]


def test_status_snapshot(lab, monkeypatch):
    s, _ = lab
    s.settings()
    u = s.user(1)
    assert u.act("start").status_code == 200

    # Une seconde connexion sous un verrou partagé bloquerait un écrivain en attente.
    def forbid_reopen(*args):
        pytest.fail("L’historique doit partager la transaction de lecture du quota.")

    monkeypatch.setattr(stream_engine, "open_read_only", forbid_reopen)
    response = u.client.get(URL + "/sessions", params={"tag": u.tag, "history": True})
    assert response.status_code == 200
    assert response.json()["rows"][0]["player_tag"] == u.tag
