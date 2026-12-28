"""Ordonnanceur partagé entre comptes. Aucun chemin de lecture ne lance une collecte."""
import asyncio
import json
import logging
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager

from fastapi import HTTPException

from app.config import ConfigurationError, Settings, load_automatic_config
from app import stream_policy as policy
from app.sqlite_backup import interrupt_stream, open_read_only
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


def active(db, account):
    if installed(db):
        return db.execute("SELECT * FROM stream_sessions WHERE active=1 AND account_id=?", (account,)).fetchone()


def finish(db, row, reason, now):
    db.execute("""UPDATE stream_sessions SET active=NULL,reason=?,ended_at=?
                  WHERE id=? AND active=1""",
               (reason, max(row["started_at"], min(now, row["expires_at"])), row["id"]))


def history(path, account, limit=1):
    with closing(open_read_only(path)) as db:
        return read_history(db, account, limit)


def read_history(db, account, limit, before=None):
    if not installed(db):
        return []
    db.row_factory = sqlite3.Row
    db.create_function("withdrawn", 1, policy.withdrawn)
    sql = """SELECT id,player_tag,started_at,expires_at,ended_at,reason,state_json
             FROM stream_sessions WHERE account_id=? AND NOT withdrawn(player_tag)"""
    params = [account]
    if before is not None:
        sql += " AND id<?"
        params.append(before)
    rows = db.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, limit))
    result = []
    for record in rows:
        item = dict(record)
        state = json.loads(item.pop("state_json"))
        state.pop("cursor", None)
        state.pop("events", None)
        result.append(dict(item, state=state))
    return result


def command(db, account, action, tag, config, generation, now):
    lives = policy.reconcile(db, now)
    row = active(db, account)
    if action == "start":
        if row or tag in lives:
            raise HTTPException(409, "Une session est déjà active pour ce compte ou ce joueur.")
    else:
        if (not row or row["player_tag"] != tag or json.loads(row["state_json"])["generation"] != generation):
            raise HTTPException(409, "Session modifiée ou indisponible.")
        if action in ("stop", "reset"):
            finish(db, row, action, now)
        elif action == "extend":
            end = row["expires_at"] + 3600
            if end > min(row["started_at"] + 28800, now + policy.quota(db, account, tag, now)["remaining"]):
                raise HTTPException(409, "Durée maximale ou quota atteint.")
            db.execute("UPDATE stream_sessions SET expires_at=? WHERE id=?", (end, row["id"]))
    if action in ("start", "reset"):
        count = db.execute("SELECT COUNT(*) FROM stream_sessions WHERE active=1").fetchone()[0]
        if count >= policy.settings(db)["capacity"]:
            raise HTTPException(409, "Capacité atteinte. Réessaie après la fin d’un live.")
        duration = min(3600 * int(config["hours"]), policy.quota(db, account, tag, now)["remaining"])
        if not duration:
            raise HTTPException(409, "Quota de streaming épuisé sur les dernières 24 heures.")
        state = dict(generation=secrets.token_hex(16), seq=0)
        db.execute("""INSERT INTO stream_sessions(account_id,player_tag,started_at,expires_at,active,state_json)
                      VALUES(?,?,?,?,1,?)""", (account, tag, now, now+duration, json.dumps(state)))


def recover(path):
    if path.is_file():
        with transaction(path) as db:
            if installed(db):
                policy.migrate(db)
                interrupt_stream(db, "interrupted")
                db.execute("DELETE FROM stream_quota WHERE ended_at<=?", (int(time.time())-policy.DAY,))


def current(path, now, purge):
    if not path.is_file():
        return {}, 60
    with transaction(path) as db:
        if not policy.exists(db, "stream_settings"):
            return {}, 60
        if purge:
            db.execute("DELETE FROM stream_quota WHERE ended_at<=?", (now-policy.DAY,))
        return policy.reconcile(db, now), policy.settings(db)["interval_s"]


def record(path, account, generation, result, clock):
    with transaction(path) as db:
        row = active(db, account)
        if not row:
            return
        state = json.loads(row["state_json"])
        now = int(clock())
        if state["generation"] != generation or now >= row["expires_at"]:
            return
        if policy.access(db, account, row["player_tag"])["reason"]:
            policy.disconnect(db, account)
            return
        config = db.execute("SELECT config_json FROM stream_overlays WHERE account_id=?", (account,))
        update_stats(db, row, state, result, json.loads(config.fetchone()[0]), now)
        db.execute("UPDATE stream_sessions SET state_json=? WHERE id=?", (json.dumps(state), row["id"]))


class StreamingEngine:
    def __init__(self, collector):
        self.collector = collector
        self.clock = time.time
        self.wake = asyncio.Event()
        self.lock = asyncio.Lock()
        self.live = {}
        self.due = {}
        self.errors = {}
        self.interval = 60
        self.next_slot = self.next_purge = 0

    @property
    def path(self):
        return self.collector.archive_path

    def generation(self, tag):
        item = self.live.get(tag)
        if item and item[1] > self.clock():
            return item[0]

    async def reload(self):
        now = self.clock()
        purge = now >= self.next_purge
        live, interval = await asyncio.to_thread(current, self.path, int(now), purge)
        if purge:
            self.next_purge = now + 60
        for tag in set(self.live) | set(live):
            if tag not in live or tag not in self.live or self.live[tag][0] != live[tag][0]:
                self.due.pop(tag, None)
                self.errors.pop(tag, None)
                if tag in live:
                    self.due[tag] = now
            elif interval != self.interval:
                self.due[tag] = max(now, self.due[tag] + interval - self.interval)
        self.live, self.interval = live, interval

    async def receive(self, tag, generation, result):
        if self.generation(tag) != generation:
            return
        try:
            await asyncio.to_thread(record, self.path, self.live[tag][2], generation, result, self.clock)
        except (sqlite3.Error, ValueError) as error:
            self.errors[tag] = "Enregistrement du bilan indisponible."
            LOGGER.warning("Bilan Streaming indisponible (%s).", getattr(error, "sqlite_errorname", type(error).__name__))
        else:
            if self.generation(tag) == generation:
                self.errors.pop(tag, None)
                self.due[tag] = self.clock() + self.interval
                self.wake.set()

    async def tick(self, manual=None, *, admin=True):
        async with self.lock:
            await self.reload()
            now = self.clock()
            if self.collector.cooldown:
                return
            if manual:
                tag = next((t for t, item in self.live.items() if item[0] == manual), None)
            else:
                if now < self.next_slot:
                    return
                tag = min((t for t in self.live if self.due[t] <= now), key=self.due.get, default=None)
            if not tag:
                return
            generation = self.live[tag][0]
            if not self.collector.is_collecting(tag):
                if not self.collector.can_stream():
                    if manual:
                        raise HTTPException(429, "Collecteur occupé. Réessaie dans quelques secondes.")
                    self.next_slot = now + 1
                    return
            try:
                token, legacy = await asyncio.to_thread(load_automatic_config)
            except ConfigurationError:
                self.errors[tag] = "Configuration API indisponible."
                self.due[tag] = now + self.interval
                return
            if self.generation(tag) != generation:
                return
            task = self.collector.reserve(
                Settings(token, tag), "manuelle" if manual else "streaming", update_legacy=tag == legacy, admin=bool(manual and admin),
            )
            if task is None:
                self.due[tag] = max(self.due[tag], now + 1)
                return
            self.next_slot = now + 1
            self.due[tag] = now + self.interval
        if not manual:
            task.add_done_callback(lambda done: self.completed(done, tag, generation))
        else:
            try:
                await asyncio.shield(task)
            except Exception:
                if self.generation(tag) == generation:
                    self.errors[tag] = "Échec de la collecte."

    def completed(self, task, tag, generation):
        if not task.cancelled() and task.exception() and self.generation(tag) == generation:
            self.errors[tag] = "Échec de la collecte."

    async def run(self):
        while True:
            self.wake.clear()
            try:
                if self.live or self.clock() >= self.next_purge:
                    await self.tick()
                delay = 60
                if self.live:
                    now = self.clock()
                    delay = max(.1, min(5, min(v[1] for v in self.live.values())-now,
                                       max(min(self.due.values())-now, self.next_slot-now, self.collector.cooldown)))
                await asyncio.wait_for(self.wake.wait(), timeout=delay)
            except asyncio.TimeoutError:
                continue
            except (sqlite3.Error, ValueError):
                LOGGER.warning("État Streaming indisponible.")
                await asyncio.sleep(5)
