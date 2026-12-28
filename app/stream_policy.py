"""Règles communes au Studio, à la réservation et à la diffusion."""
import hashlib
import json
import secrets
import sqlite3
import time

from app.config import ConfigurationError, load_player_tag, withdrawn
from app.sqlite_backup import STREAM_OBJECTS, interrupt_stream, stream_version

DAY = 86400
DEFAULTS = dict(mode="admin", capacity=10, hours=8, interval_s=60)


def exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (name,)).fetchone() is not None


def migrate(db):
    """Appelé sous BEGIN IMMEDIATE. Ne pas utiliser executescript (commit implicite)."""
    if not db.in_transaction:
        raise RuntimeError("Transaction obligatoire.")
    version = stream_version(db)
    if version == 3:
        return
    if version == 2:
        interrupt_stream(db, "interrupted")
        db.execute("ALTER TABLE stream_sessions RENAME TO stream_sessions_v2")
        db.execute("DROP INDEX stream_history")
    for sql in STREAM_OBJECTS.values():
        db.execute(sql)
    db.execute("INSERT INTO stream_settings(id,salt) VALUES(1,?)", (secrets.token_bytes(32),))
    if version == 2:
        db.execute("INSERT INTO stream_sessions SELECT * FROM stream_sessions_v2")
        for a, b in (("stream_sessions_v2", "stream_sessions"), ("stream_sessions", "stream_sessions_v2")):
            if db.execute(f"SELECT * FROM {a} EXCEPT SELECT * FROM {b} LIMIT 1").fetchone():
                raise sqlite3.IntegrityError("Copie incomplète des lives.")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise sqlite3.IntegrityError("Relations Streaming invalides.")
        db.execute("DROP TABLE stream_sessions_v2")
    stream_version(db)


def settings(db):
    if not exists(db, "stream_settings"):
        return DEFAULTS.copy()
    row = db.execute("SELECT mode,capacity,hours,interval_s FROM stream_settings WHERE id=1").fetchone()
    return dict(zip(DEFAULTS, row))


def identity(db, account):
    cols = {r[1] for r in db.execute("PRAGMA table_info(brawliprout_accounts)")}
    email = "CASE WHEN email_verified_at IS NOT NULL THEN email_key END" if {
        "email_key", "email_verified_at"} <= cols else "NULL"
    row = db.execute(f"SELECT primary_tag,{email} FROM brawliprout_accounts WHERE id=?", (account,)).fetchone()
    return tuple(row) if row else (None, None)


def tracked(db, tag):
    if db.execute("SELECT 1 FROM brawliprout_accounts WHERE primary_tag=? LIMIT 1", (tag,)).fetchone():
        return True
    try:
        return tag == load_player_tag()
    except ConfigurationError:
        return False


def access(db, account, tag=None):
    primary, email = identity(db, account)
    if withdrawn(primary):
        primary = None
    admin = bool(exists(db, "brawliprout_admins") and db.execute(
        "SELECT 1 FROM brawliprout_admins WHERE account_id=?", (account,)).fetchone())
    flags = None
    if exists(db, "stream_access"):
        flags = db.execute("SELECT beta,suspended FROM stream_access WHERE account_id=?", (account,)).fetchone()
    beta, suspended = flags or (0, 0)
    mode = settings(db)["mode"]
    reason = ""
    if withdrawn(tag):
        reason = "Profil indisponible."
    elif suspended:
        reason = "Ton accès au Streaming Studio est suspendu."
    elif mode == "off":
        reason = "Le Streaming Studio est temporairement désactivé."
    elif not admin:
        if not email:
            reason = "Vérifie ton adresse e-mail dans les paramètres."
        elif not primary:
            reason = "Choisis un profil principal pour activer son suivi."
        elif mode == "admin" or (mode == "beta" and not beta):
            reason = ("Studio en accès limité aux administrateurs." if mode == "admin"
                      else "Studio en accès limité aux invités de la bêta.")
        elif tag and primary != tag:
            reason = "Seul ton profil principal est autorisé."
    elif tag and not tracked(db, tag):
        reason = "Choisis un profil déjà suivi."
    return dict(admin=admin, primary=primary, reason=reason)


def disconnect(db, account, now=None):
    if now is not None and exists(db, "stream_sessions"):
        db.execute("""UPDATE stream_sessions SET active=NULL,reason='revoked',
                      ended_at=max(started_at,min(expires_at,?)) WHERE account_id=? AND active=1""", (now, account))
    else:
        interrupt_stream(db, "revoked", account)
    if exists(db, "stream_overlays"):
        db.execute("UPDATE stream_overlays SET token_hash=NULL WHERE account_id=?", (account,))


def fingerprint(salt, kind, value):
    return hashlib.sha256(salt + kind + value.encode()).digest()


def retain_usage(db, account, email, now=None):
    if not exists(db, "stream_sessions"):
        return
    migrate(db)
    now = int(time.time()) if now is None else now
    salt = db.execute("SELECT salt FROM stream_settings").fetchone()[0]
    db.execute("DELETE FROM stream_quota WHERE ended_at<=?", (now-DAY,))
    for tag, start, end in db.execute("""SELECT player_tag,started_at,coalesce(ended_at,min(expires_at,?))
            FROM stream_sessions WHERE account_id=? AND started_at>?""", (now, account, now-DAY-28800)):
        if end > max(start, now-DAY):
            for kind, value in ((b"tag:", tag), (b"email:", email)):
                if value:
                    db.execute("INSERT INTO stream_quota VALUES(?,?,?)",
                               (fingerprint(salt, kind, value), start, end))


def quota(db, account, tag, now):
    limit = settings(db)["hours"] * 3600
    intervals = {"account": [], "tag": []}
    if exists(db, "stream_settings"):
        floor = now - DAY
        salt = db.execute("SELECT salt FROM stream_settings").fetchone()[0]
        email = identity(db, account)[1]
        for kind, column, value, prefix, key in (
            ("account", "account_id", account, b"email:", email), ("tag", "player_tag", tag, b"tag:", tag)
        ):
            spans = list(db.execute(f"""SELECT started_at,coalesce(ended_at,min(expires_at,?))
                FROM stream_sessions WHERE {column}=? AND started_at>?""", (now, value, floor-28800)))
            if key:
                spans.extend(db.execute("SELECT started_at,ended_at FROM stream_quota WHERE ended_at>? AND identity_hash=?",
                                        (floor, fingerprint(salt, prefix, key))))
            intervals[kind] = sorted((max(a, floor), min(b, now)) for a, b in spans if b > floor and a < now)

    used = {k: sum(b-a for a, b in spans) for k, spans in intervals.items()}
    bottleneck = max(used.values())
    release = []
    for kind, spans in intervals.items():
        if used[kind] >= min(limit, bottleneck):
            excess = max(0, used[kind]-limit)
            for a, b in spans:
                if b-a > excess:
                    release.append(a+DAY+excess+1)
                    break
                excess -= b-a
    return dict(limit=limit, used=used, remaining=max(0, limit-bottleneck), release=max(release, default=None))


def reconcile(db, now):
    """Retourne les réservations encore éligibles, y compris après une action hors processus."""
    for row in db.execute("SELECT * FROM stream_sessions WHERE active=1").fetchall():
        if row["expires_at"] <= now:
            db.execute("UPDATE stream_sessions SET active=NULL,reason='expired',ended_at=expires_at WHERE id=?",
                       (row["id"],))
        elif access(db, row["account_id"], row["player_tag"])["reason"]:
            disconnect(db, row["account_id"], now)
    return {r["player_tag"]: (json.loads(r["state_json"])["generation"], r["expires_at"], r["account_id"])
            for r in db.execute("SELECT * FROM stream_sessions WHERE active=1 ORDER BY id")}
