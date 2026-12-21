"""Ordonnanceur privé. Aucun chemin de lecture ne lance une collecte."""
import asyncio
import json
import logging
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager

from fastapi import HTTPException

from app.config import ConfigurationError, Settings, load_automatic_config
from app.sqlite_backup import SESSION_INDEX, SESSION_SCHEMA, interrupt_stream, open_read_only
from app.stream_stats import update_stats

LOGGER = logging.getLogger("uvicorn.error")


@contextmanager
def transaction(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        yield db


def installed(db):
    return db.execute("SELECT 1 FROM sqlite_schema WHERE name='stream_sessions'").fetchone()


def active(db):
    if installed(db):
        return db.execute("SELECT * FROM stream_sessions WHERE active=1").fetchone()


def finish(db, row, reason, now):
    db.execute("""UPDATE stream_sessions SET active=NULL,reason=?,ended_at=?
                  WHERE id=? AND active=1""",
               (reason, max(row["started_at"], min(now, row["expires_at"])), row["id"]))


def history(path, account, limit=1):
    with closing(open_read_only(path)) as db:
        if not installed(db):
            return []
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT id,player_tag,started_at,expires_at,ended_at,reason,state_json
                             FROM stream_sessions WHERE account_id=? ORDER BY id DESC LIMIT ?""", (account, limit))
        result = []
        for record in rows:
            item = dict(record)
            state = json.loads(item.pop("state_json"))
            state.pop("cursor", None)
            state.pop("events", None)
            result.append(dict(item, state=state))
        return result


def command(db, account, action, tag, config, generation, now):
    if not installed(db):
        db.execute(SESSION_SCHEMA)
        db.execute(SESSION_INDEX)
    row = active(db)
    if row and row["expires_at"] <= now:
        finish(db, row, "expired", now)
        row = None
    if action == "start":
        if row:
            raise HTTPException(409, "Une session est déjà active.")
    else:
        if (not row or row["account_id"] != account or row["player_tag"] != tag
                or json.loads(row["state_json"])["generation"] != generation):
            raise HTTPException(409, "Session modifiée ou indisponible.")
        if action in ("stop", "reset"):
            finish(db, row, action, now)
        elif action == "extend":
            if row["expires_at"] + 3600 > row["started_at"] + 28800:
                raise HTTPException(409, "Durée maximale atteinte.")
            db.execute("UPDATE stream_sessions SET expires_at=expires_at+3600 WHERE active=1")
    if action in ("start", "reset"):
        state = dict(generation=secrets.token_hex(16), seq=0)
        db.execute("""INSERT INTO stream_sessions(account_id,player_tag,started_at,expires_at,active,state_json)
                      VALUES(?,?,?,?,1,?)""",
                   (account, tag, now, now + 3600 * int(config["hours"]), json.dumps(state)))


def recover(path):
    if path.is_file():
        with transaction(path) as db:
            interrupt_stream(db, "interrupted")


def current(path, now):
    with closing(open_read_only(path)) as db:
        db.row_factory = sqlite3.Row
        row = active(db)
        if not row:
            return None
        if row["expires_at"] <= now:
            with transaction(path) as writer:
                live = active(writer)
                if live and live["expires_at"] <= now:
                    finish(writer, live, "expired", now)
            return None
        return row["player_tag"], json.loads(row["state_json"])["generation"], row["expires_at"]


def record(path, generation, result, clock):
    with transaction(path) as db:
        row = active(db)
        if not row:
            return
        state = json.loads(row["state_json"])
        now = int(clock())
        if state["generation"] != generation or now >= row["expires_at"]:
            return
        config = db.execute("SELECT config_json FROM stream_overlays WHERE account_id=?", (row["account_id"],))
        update_stats(db, row, state, result, json.loads(config.fetchone()[0]), now)
        db.execute("UPDATE stream_sessions SET state_json=? WHERE id=?", (json.dumps(state), row["id"]))


class StreamingEngine:
    def __init__(self, collector):
        self.collector = collector
        self.clock = time.time
        self.wake = asyncio.Event()
        self.lock = asyncio.Lock()
        self.live = None
        self.due = 0
        self.error = None

    @property
    def path(self):
        return self.collector.archive_path

    def generation(self, tag):
        if self.live and self.live[0] == tag and self.live[2] > self.clock():
            return self.live[1]

    async def reload(self):
        live = await asyncio.to_thread(current, self.path, int(self.clock()))
        if not live or not self.live or self.live[1] != live[1]:
            self.due = self.clock()
            self.error = None
        self.live = live

    async def receive(self, generation, result):
        if generation:
            try:
                await asyncio.to_thread(record, self.path, generation, result, self.clock)
            except (sqlite3.Error, ValueError):
                self.error = "Enregistrement du bilan indisponible."
                LOGGER.warning("Bilan Streaming indisponible.")
            else:
                if self.live and generation == self.live[1]:
                    self.error = None
                    self.due = self.clock() + 60
                    self.wake.set()

    async def tick(self, manual=None):
        async with self.lock:
            await self.reload()
            if not self.live or (manual and manual != self.live[1]):
                return
            tag, generation, _ = self.live
            if (not manual and self.due > self.clock()) or self.collector.cooldown:
                return
            try:
                token, legacy = await asyncio.to_thread(load_automatic_config)
            except ConfigurationError:
                self.error = "Configuration API indisponible."
                self.due = self.clock() + 60
                return
            if self.generation(tag) != generation:
                return
            # Réserver la tâche sous verrou, sans attendre le réseau pour autoriser l'arrêt.
            task = self.collector.reserve(
                Settings(token, tag), "manuelle" if manual else "streaming", update_legacy=tag == legacy,
            )
            if task is None:
                return
            self.due = self.clock() + 60
        if not manual:
            task.add_done_callback(lambda done: self.completed(done, generation))
        else:
            try:
                await asyncio.shield(task)
            except Exception:
                if self.generation(tag) == generation:
                    self.error = "Échec de la collecte."

    def completed(self, task, generation):
        if not task.cancelled() and task.exception() and self.live and self.live[1] == generation:
            self.error = "Échec de la collecte."

    async def run(self):
        while True:
            self.wake.clear()
            try:
                if self.live:
                    await self.tick()
                delay = None
                if self.live:
                    now = self.clock()
                    delay = max(.1, min(5, self.live[2]-now, max(self.due-now, self.collector.cooldown)))
                await asyncio.wait_for(self.wake.wait(), timeout=delay)
            except asyncio.TimeoutError:
                continue
            except (sqlite3.Error, ValueError):
                self.error = "État Streaming indisponible."
                await asyncio.sleep(5)
