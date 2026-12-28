"""Pilotage des lives. Ne charge ni configuration graphique ni jeton de diffusion."""
import json
import sqlite3
from contextlib import closing

from fastapi import HTTPException

from app import stream_engine, stream_policy as policy
from app.sqlite_backup import open_read_only
from app.streaming import verify_actor

MODES = {"off": "Désactivé", "admin": "Administrateurs", "beta": "Bêta sur invitation",
         "verified": "Comptes vérifiés"}


def dashboard(path, now):
    with closing(open_read_only(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        prefs = policy.settings(db)
        lives, members = [], []
        if policy.exists(db, "stream_settings"):
            for row in db.execute("""SELECT s.*, a.username FROM stream_sessions s JOIN brawliprout_accounts a
                                  ON s.account_id=a.id WHERE active=1 ORDER BY started_at"""):
                if policy.withdrawn(row["player_tag"]):
                    continue
                state = json.loads(row["state_json"])
                lives.append(dict(id=row["id"], name=row["username"], tag=row["player_tag"],
                                  start=row["started_at"], elapsed=max(0, now-row["started_at"]),
                                  left=max(0, row["expires_at"]-now), success=state.get("success"),
                                  error=state.get("error"), generation=state["generation"]))
            members = db.execute("""SELECT a.id,username,beta,suspended FROM stream_access
                                    JOIN brawliprout_accounts a ON account_id=a.id
                                    WHERE beta=1 OR suspended=1 ORDER BY username""").fetchall()
        return dict(prefs=prefs, lives=lives, members=members, modes=MODES,
                    estimate=7200*prefs["capacity"]//prefs["interval_s"])


def apply(path, session, fields, now):
    action = fields.get("action")
    if fields.get("confirm") != "yes":
        raise HTTPException(422, "Confirmation obligatoire.")
    with stream_engine.transaction(path) as db:
        verify_actor(db, session)
        if not policy.access(db, session.account.id)["admin"]:
            raise HTTPException(403)
        policy.migrate(db)
        if action in ("settings", "off"):
            if action == "off":
                db.execute("UPDATE stream_settings SET mode='off'")
            else:
                mode = fields.get("mode")
                try:
                    cap, hours, interval = (int(fields[k]) for k in ("capacity", "hours", "interval_s"))
                except (KeyError, ValueError):
                    raise HTTPException(422) from None
                if mode not in MODES or not 1 <= cap <= 50 or hours not in (2,4,6,8) or interval not in (60,90,120):
                    raise HTTPException(422)
                db.execute("UPDATE stream_settings SET mode=?,capacity=?,hours=?,interval_s=?",
                           (mode, cap, hours, interval))
        elif action == "stop":
            row = db.execute("SELECT * FROM stream_sessions WHERE id=? AND active=1", (fields.get("id"),)).fetchone()
            if not row or json.loads(row["state_json"])["generation"] != fields.get("generation"):
                raise HTTPException(409, "Cette session est terminée.")
            stream_engine.finish(db, row, "stop", now)
        elif action in ("allow", "remove", "suspend", "restore"):
            row = db.execute("SELECT id FROM brawliprout_accounts WHERE id=?", (fields.get("account"),)).fetchone()
            if not row:
                raise HTTPException(404, "Compte inconnu.")
            column = "beta" if action in ("allow", "remove") else "suspended"
            db.execute(f"""INSERT INTO stream_access(account_id,{column}) VALUES(?,?)
                           ON CONFLICT(account_id) DO UPDATE SET {column}=excluded.{column}""",
                       (row[0], int(action in ("allow", "suspend"))))
        else:
            raise HTTPException(422)
        policy.reconcile(db, now)
        if policy.exists(db, "stream_overlays"):
            for user, tag in db.execute("SELECT account_id,player_tag FROM stream_overlays WHERE token_hash IS NOT NULL").fetchall():
                if policy.access(db, user, tag)["reason"]:
                    policy.disconnect(db, user, now)
        if action == "settings":
            for row in db.execute("SELECT * FROM stream_sessions WHERE active=1").fetchall():
                left = policy.quota(db, row["account_id"], row["player_tag"], now)["remaining"]
                if not left:
                    stream_engine.finish(db, row, "expired", now)
                else:
                    db.execute("UPDATE stream_sessions SET expires_at=min(expires_at,?) WHERE id=?", (now+left, row["id"]))
