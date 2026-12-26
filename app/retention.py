"""Simulation en lecture seule et maintenance ponctuelle, jamais appelée au démarrage."""

import argparse
import calendar
import os
import secrets
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from time import time

from app.admin_stats import columns, count, snapshot
from app.config import load_database_path
from app.retention_state import followed, legacy_tag
from app.sqlite_backup import InvalidBackup, retention_installed, stream_version, verify_quarantine_schema

DAY = 86400
BATCH = 25


def anniversary(stamp, years=1):
    """Année civile UTC, avec le 28 février comme anniversaire du 29 si nécessaire."""
    moment = datetime.fromtimestamp(stamp, timezone.utc)
    year = moment.year + years
    day = min(moment.day, calendar.monthrange(year, moment.month)[1])
    return int(moment.replace(year=year, day=day).timestamp())


def account_decision(now, activity, *, admin, connected, verified, reserved=False, notified=None):
    """Décision conservatrice. Une date de création ou de collecte n'est jamais une activité."""
    if admin or connected:
        return "protected"
    if type(activity) is not int or not 0 < activity <= now:
        return "unknown"
    if not verified:
        return "unreachable"
    due = anniversary(activity)
    if now < due - 30 * DAY:
        return "keep"
    if not reserved:
        return "warn" if notified is None else "review"
    if type(notified) is not int or not due - 30 * DAY <= notified <= now:
        return "review"
    return "eligible" if now >= max(due, notified + 30 * DAY) else "waiting"


def archive_due(now, stopped, *, tracked):
    return not tracked and type(stopped) is int and 0 < stopped <= now and anniversary(stopped, 2) <= now


def _old_streams(db, now):
    try:
        version = stream_version(db)
    except InvalidBackup as error:
        raise sqlite3.DatabaseError("Structure Streaming à contrôler.") from error
    if not version:
        return []
    # Exclure les dates manquantes ou incohérentes, ainsi que tout live encore actif.
    return [
        row[0] for row in db.execute("""
        SELECT id, ended_at FROM stream_sessions
        WHERE active IS NULL AND typeof(ended_at)='integer' AND ended_at>0
          AND typeof(started_at)='integer' AND started_at BETWEEN 1 AND ended_at
          AND ended_at<=? AND reason IS NOT NULL
        ORDER BY ended_at, id LIMIT ?
    """, (now - 365 * DAY, BATCH)) if anniversary(row[1]) <= now]


def _accounts(db, now):
    """Compatibilité avec les comptes antérieurs à la vérification email et à la conservation."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    if "brawliprout_accounts" not in tables:
        return
    fields = {r[1] for r in db.execute("PRAGMA table_info(brawliprout_accounts)")}
    email = "a.email, a.email_verified_at" if {"email", "email_verified_at"} <= fields else "NULL,NULL"
    admin = ("EXISTS(SELECT 1 FROM brawliprout_admins WHERE account_id=a.id)"
             if "brawliprout_admins" in tables else "0")
    live = ("EXISTS(SELECT 1 FROM stream_sessions WHERE account_id=a.id AND active=1)"
            if "stream_sessions" in tables else "0")
    installed = retention_installed(db)
    state = "r.activity_at,r.notice_key,r.notified_at" if installed else "NULL,NULL,NULL"
    join = "LEFT JOIN retention_accounts r ON r.account_id=a.id" if installed else ""
    rows = db.execute(f"""SELECT a.id,{email},{admin},{live},s.account_id,{state}
        FROM brawliprout_accounts a {join}
        LEFT JOIN (SELECT DISTINCT account_id FROM brawliprout_sessions WHERE expires_at>?) s
        ON a.id=s.account_id ORDER BY a.id""", (now,))
    for owner, address, verified_at, protected, active, connected, stamp, key, sent in rows:
        decision = account_decision(now, stamp, admin=protected, connected=connected is not None or active,
                                    verified=bool(address and verified_at), reserved=key is not None, notified=sent)
        yield owner, address, decision, stamp


def _stopped(db, now):
    if not retention_installed(db):
        return
    legacy = legacy_tag()
    for tag, stamp in db.execute("SELECT player_tag,stopped_at FROM retention_players WHERE stopped_at IS NOT NULL"):
        if archive_due(now, stamp, tracked=followed(db, tag, legacy)):
            yield tag


def report(path, now):
    with snapshot(path) as db:
        total = count(db, "brawliprout_accounts")
        admins = count(db, "brawliprout_admins")
        shared = db.execute("""
            SELECT COUNT(*) FROM (
              SELECT primary_tag FROM brawliprout_accounts WHERE primary_tag IS NOT NULL
              GROUP BY primary_tag HAVING COUNT(*) > 1
            )
        """).fetchone()[0] if total else 0
        sessions = 0
        if columns(db, "brawliprout_sessions"):
            sessions = db.execute("SELECT COUNT(DISTINCT account_id) FROM brawliprout_sessions WHERE expires_at>?",
                                  (now,)).fetchone()[0]
        decisions = Counter()
        undated = 0
        for _, _, decision, stamp in _accounts(db, now):
            decisions[decision] += 1
            undated += int(type(stamp) is not int or not 0 < stamp <= now)
        return {"accounts": total, "admins": admins, "connected": sessions, "shared": shared,
                "undated": undated, "streams": len(_old_streams(db, now)),
                "warn": decisions["warn"], "waiting": decisions["waiting"], "review": decisions["review"],
                "eligible": decisions["eligible"], "unreachable": decisions["unreachable"],
                "stopped": sum(1 for _ in _stopped(db, now))}


@contextmanager
def _maintenance(path, mode):
    if os.getenv("BRAWL_RETENTION_MODE") != mode:
        raise PermissionError("Opération non activée par le propriétaire.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=1)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        verify_quarantine_schema(db)
        if stream_version(db) == 2:
            raise InvalidBackup("Mettre à jour le Studio avant toute maintenance.")
        yield db, int(time())


def maintain_streams(path, *, apply=False):
    if not apply:
        return report(path, int(time()))["streams"]
    with _maintenance(path, "streams") as (db, now):
        ids = _old_streams(db, now)
        if ids:
            db.executemany("DELETE FROM stream_sessions WHERE id=? AND active IS NULL", [(i,) for i in ids])
        return len(ids)


def notify_one(path, sender):
    """Réserver avant l'appel distant. Une réponse ambiguë impose une revue manuelle."""
    with _maintenance(path, "warn") as (db, now):
        row = next((r for r in _accounts(db, now) if r[2] == "warn"), None)
        if not row:
            return 0
        owner, address, _, _ = row
        key = secrets.token_urlsafe(32)
        db.execute("UPDATE retention_accounts SET notice_key=? WHERE account_id=?", (key, owner))
    sender.send_inactivity_notice(address, key)
    with _maintenance(path, "warn") as (db, confirmed):
        # Une reconnexion pendant la livraison invalide la réservation dans la même transaction.
        return db.execute("""UPDATE retention_accounts SET notified_at=?
            WHERE account_id=? AND notice_key=? AND notified_at IS NULL""", (confirmed, owner, key)).rowcount


def remove_one(path):
    from app.account_deletion import _erase_account
    from app.account_security import _CHANGE_TABLE, _Credentials
    from app.admin_access import SCHEMA

    with _maintenance(path, "accounts") as (db, now):
        row = next((r for r in _accounts(db, now) if r[2] == "eligible"), None)
        if not row:
            return 0
        # Réutiliser les contrôles du parcours de suppression et la conservation des quotas.
        db.execute(SCHEMA)
        db.execute(_CHANGE_TABLE)
        credentials = db.execute("""SELECT id,password_hash,email,email_key,email_verified_at
            FROM brawliprout_accounts WHERE id=?""", (row[0],)).fetchone()
        _erase_account(db, _Credentials(*credentials), now)
        return 1


HISTORY = {
    "battles": ("archived_at", ("battle_key",)),
    "account_trophy_points": ("recorded_at", ("id",)),
    "brawler_trophy_points": ("recorded_at", ("id",)),
    "account_prestige_trophy_points": ("recorded_at", ("rowid",)),
    "account_prestige_trophy_points_v2": ("recorded_at", ("recorded_at",)),
    "ranked_profile_points": ("last_seen", ("recorded_at",)),
}


def _dated(value, now):
    if isinstance(value, str):
        try:
            date = datetime.fromisoformat(value)
            if date.tzinfo is None:
                return False
            value = int(date.timestamp())
        except (ValueError, OverflowError, OSError):
            return False
    return archive_due(now, value, tracked=False)


def remove_history(path):
    """Un seul lot global, sans effacer les relevés récents d'une nouvelle consultation."""
    with _maintenance(path, "history") as (db, now):
        removed = 0
        finished = []
        for tag in _stopped(db, now):
            empty = True
            for table, (stamp, keys) in HISTORY.items():
                fields = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                if keys == ("rowid",) and fields and "rowid" not in fields:
                    fields.add("rowid")
                elif keys == ("rowid",):
                    continue
                if not {"player_tag", stamp, *keys} <= fields:
                    if fields:
                        empty = False
                    continue
                ids = []
                for value, *identity in db.execute(
                    f"SELECT {stamp},{','.join(keys)} FROM {table} WHERE player_tag=?", (tag,)
                ):
                    if _dated(value, now):
                        ids.append((tag, *identity))
                    else:
                        empty = False
                    if len(ids) == BATCH - removed:
                        break
                match = " AND ".join(f"{key}=?" for key in keys)
                if ids:
                    deleted = db.executemany(f"DELETE FROM {table} WHERE player_tag=? AND {match}", ids).rowcount
                    if deleted != len(ids):
                        raise sqlite3.IntegrityError("Lot de conservation incohérent.")
                    removed += deleted
                    if removed == BATCH:
                        return removed
            if empty:
                finished.append((tag,))
                if len(finished) == BATCH:
                    break
        db.executemany("DELETE FROM retention_players WHERE player_tag=? AND stopped_at IS NOT NULL", finished)
        return removed


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--apply", choices=("warn", "accounts", "history", "streams"))
    opts = parser.parse_args()
    path = load_database_path()
    if not opts.apply:
        print("Simulation", report(path, int(time())))
        return
    if opts.apply == "warn":
        from app.resend_email import ResendEmailSender
        result = notify_one(path, ResendEmailSender())
    elif opts.apply == "accounts":
        result = remove_one(path)
    elif opts.apply == "history":
        result = remove_history(path)
    else:
        result = maintain_streams(path, apply=True)
    print("Éléments traités", result)


if __name__ == "__main__":
    main()
