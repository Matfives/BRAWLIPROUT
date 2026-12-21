"""Deux lecteurs logiques par live, horloge contrôlée et instantané SQLite en mémoire."""
import asyncio
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from starlette.requests import Request
from conftest import battlelog, archive_path, client_factory, collector_factory, isolated_config, profile, registration_mailer
from test_stream_multi import lab, CONFIG
from app import streaming, stream_engine


def test_readers(lab, monkeypatch):
    s, calls = lab
    s.settings(capacity=50)
    # Trois adresses de documentation pour simuler des réseaux partagés.
    requests = []
    for i in range(50):
        u = s.user(i+1)
        token = u.act("issue").json()["token"]
        for _ in range(2):
            requests.append(Request(dict(type="http", app=s.admin.app, client=(f"192.0.2.{i%3+1}", 443),
                                         headers=[(b"authorization", ("Bearer "+token).encode())])))
    with closing(sqlite3.connect(":memory:")) as db, closing(sqlite3.connect(s.db)) as src:
        src.backup(db)
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT account_id,player_tag FROM stream_overlays"):
            stream_engine.command(db, row[0], "start", row[1], dict(CONFIG, hours="8"), "", s.now)
        db.commit()
        db.execute("PRAGMA query_only=ON")

        class Reader:
            def execute(self, *args):
                return db.execute(*args)

            def close(self):
                db.rollback()

        async def storage(fn, *args, **kwargs):
            return fn(*args, **kwargs)

        monkeypatch.setattr(streaming, "open_read_only", lambda _: Reader())
        monkeypatch.setattr(streaming, "storage", storage)
        monkeypatch.setattr(streaming, "monotonic", lambda: s.now)
        results = []

        async def simulate(n):
            read = streaming.broadcast_router(None).routes[1].endpoint
            start = s.now
            reads = 0
            for second in range(0, 28800, 5):
                s.now = start+second
                for request in requests[:2*n]:
                    result = await read(request)
                    assert result.status_code == 200 and b'"generation"' in result.body
                    reads += 1
                if second+5 in (7200, 14400, 28800):
                    results.append(dict(n=n, hours=(second+5)//3600, reads=reads))
            assert reads == 11520*n and not calls
            Path(".pytest_cache/readers.json").write_text(json.dumps(results))

        for n in (1, 5, 10, 25, 50):
            asyncio.run(simulate(n))
