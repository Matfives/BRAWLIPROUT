"""Collecte mutualisée. Une page incomplète ne vaut jamais absence."""
import asyncio
import logging
import sqlite3
from contextlib import closing
from functools import partial
from urllib.parse import urlencode

from app.brawl_api import BrawlAPIError, BrawlClient
from app.api_pause import writer_lock
from app.sqlite_backup import APPLICATION_TABLES
from app.clubs import option, utcnow
from app.config import ConfigurationError, Settings, load_automatic_config, normalize_tag

SCHEMA = {
    "club_rank_runs": """CREATE TABLE club_rank_runs (
        zone TEXT NOT NULL, stamp INTEGER NOT NULL, state TEXT NOT NULL,
        PRIMARY KEY(zone, stamp)
    ) WITHOUT ROWID""",
    "club_rank_points": """CREATE TABLE club_rank_points (
        tag TEXT NOT NULL, zone TEXT NOT NULL, stamp INTEGER NOT NULL,
        rank INTEGER NOT NULL, trophies INTEGER NOT NULL,
        PRIMARY KEY(tag, zone, stamp)
    ) WITHOUT ROWID""",
}
ZONES = {"FR": "France", "global": "Monde"}


def interval():
    return option("RANK_INTERVAL_MINUTES", 30, 5) * 60


def save(path, zone, stamp, state, rows):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for sql in SCHEMA.values():
            db.execute(sql.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS "))
        db.execute("INSERT INTO club_rank_runs VALUES(?,?,?)", (zone, stamp, state))
        db.executemany("INSERT INTO club_rank_points VALUES(?,?,?,?,?)",
                       ((tag, zone, stamp, rank, trophies) for tag, rank, trophies in rows))


async def top(api, zone, pause):
    rows, tags, cursors = [], set(), set()
    params = {"limit": 200}
    for _ in range(4):
        if pause.remaining():
            return "paused", []
        page = await api._get(f"rankings/{zone}/clubs?" + urlencode(params))
        items = page.get("items")
        if not isinstance(items, list) or not items or len(items) > params["limit"]:
            return "invalid", []
        for item in items:
            if not isinstance(item, dict):
                return "invalid", []
            tag, rank, trophies = (item.get(k) for k in ("tag", "rank", "trophies"))
            try:
                if (not isinstance(tag, str) or not 3 <= len(tag) <= 16 or normalize_tag(tag) != tag
                        or tag in tags or type(rank) is not int or rank != len(rows) + 1
                        or type(trophies) is not int or trophies < 0):
                    return "invalid", []
            except ConfigurationError:
                return "invalid", []
            tags.add(tag)
            rows.append((tag, rank, trophies))
        if len(rows) == 200:
            return "ok", rows
        paging = page.get("paging")
        tokens = paging.get("cursors") if isinstance(paging, dict) else None
        after = tokens.get("after") if isinstance(tokens, dict) else None
        if not isinstance(after, str) or not after or len(after) > 1024 or after in cursors:
            return "invalid", []
        cursors.add(after)
        params = {"limit": 200 - len(rows), "after": after}
    return "invalid", []


def due(path, stamp):
    if not path.is_file():
        return True
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='club_rank_runs'").fetchone():
            return True
        last = db.execute("SELECT max(stamp) FROM club_rank_runs WHERE zone='FR'").fetchone()[0]
        return last is None or stamp - last >= interval()


async def cycle(service):
    stamp = int(utcnow().timestamp())
    if service.api_pause.remaining() or not await asyncio.to_thread(due, service.path, stamp):
        return
    token, _ = load_automatic_config()
    async with service.factory() as client:
        api = BrawlClient(client, Settings(token=token, player_tag=""),
                          partial(service.metrics.record_api, "classements clubs"))
        for zone in ZONES:
            async with service.lock:
                try:
                    state, rows = await top(api, zone, service.api_pause)
                except BrawlAPIError as error:
                    if error.status_code == 429:
                        service.api_pause.defer(error.retry_after or 60)
                    state, rows = "error", []
                if state in ("invalid", "error"):
                    service.errors += 1
                await asyncio.to_thread(save, service.path, zone, stamp, state, rows)


async def run(service):
    while True:
        try:
            if option("RANK_ENABLED", 0, 0) == 1:
                if not SCHEMA.keys() <= APPLICATION_TABLES:
                    logging.getLogger(__name__).error("Classements bloqués : restauration non validée")
                    return
                with writer_lock(service.path.with_suffix(".rankings.lock")) as acquired:
                    if acquired:
                        await cycle(service)
        except (ConfigurationError, sqlite3.Error, OSError):
            logging.getLogger(__name__).warning("Classements clubs indisponibles")
        await asyncio.sleep(interval())
