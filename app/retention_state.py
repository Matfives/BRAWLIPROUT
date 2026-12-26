"""Repères durables. Les écritures partagent la transaction de l'action d'origine."""

import os
import sqlite3
from contextlib import closing
from time import time

from app.config import ConfigurationError, _read_local_env, normalize_tag
from app.sqlite_backup import RETENTION_TABLES, retention_installed


def ensure(db):
    if not db.in_transaction:
        raise RuntimeError("Transaction de conservation obligatoire.")
    if not retention_installed(db):
        for sql in RETENTION_TABLES.values():
            db.execute(sql)


def activity(db, owner, now):
    ensure(db)
    db.execute("""INSERT INTO retention_accounts(account_id,activity_at) VALUES(?,?)
        ON CONFLICT(account_id) DO UPDATE SET activity_at=max(activity_at,excluded.activity_at),
        notice_key=NULL, notified_at=NULL""", (owner, now))


def legacy_tag():
    raw = os.getenv("BRAWL_PLAYER_TAG")
    if raw is None:
        raw = _read_local_env().get("BRAWL_PLAYER_TAG")
    return normalize_tag(raw) if raw and raw.strip() else None


def followed(db, tag, legacy):
    if legacy == tag or db.execute("SELECT 1 FROM brawliprout_accounts WHERE primary_tag=? LIMIT 1", (tag,)).fetchone():
        return True
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='stream_sessions'").fetchone():
        return bool(db.execute("SELECT 1 FROM stream_sessions WHERE active=1 AND player_tag=?", (tag,)).fetchone())
    return False


def tracking(db, tag, now):
    ensure(db)
    try:
        protected = followed(db, tag, legacy_tag())
    except ConfigurationError:
        protected = True
    db.execute("""INSERT INTO retention_players(player_tag,stopped_at) VALUES(?,?)
        ON CONFLICT(player_tag) DO UPDATE SET stopped_at=excluded.stopped_at""",
               (tag, None if protected else now))


def observe_following(path):
    """Observer les suivis courants avant le premier cycle, sans dater les archives orphelines."""
    if not path.is_file():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='brawliprout_accounts'").fetchone():
            return
        ensure(db)
        try:
            legacy = legacy_tag()
        except ConfigurationError:
            return  # Ne jamais déduire une fin de suivi d’une configuration illisible.
        tags = {row[0] for row in db.execute(
            "SELECT DISTINCT primary_tag FROM brawliprout_accounts WHERE primary_tag IS NOT NULL")}
        if legacy:
            tags.add(legacy)
        previous = {row[0] for row in db.execute("SELECT player_tag FROM retention_players WHERE stopped_at IS NULL")}
        db.executemany("""INSERT INTO retention_players(player_tag) VALUES(?)
            ON CONFLICT(player_tag) DO UPDATE SET stopped_at=NULL""", [(tag,) for tag in tags - previous])
        now = int(time())
        db.executemany("UPDATE retention_players SET stopped_at=? WHERE player_tag=?",
                       [(now, tag) for tag in previous - tags if not followed(db, tag, legacy)])
