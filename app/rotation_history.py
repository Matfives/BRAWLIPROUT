"""Historique privé des lots normalisés. Aucun accès réseau."""
import logging
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from time import time

from app.sqlite_backup import ROTATION_SCHEMA, check_rotation_schema, InvalidBackup

MAX_GAP = 1800
LAST_FAILURE = {}


def history_path(archive):
    path = archive.with_name("rotations.sqlite3")
    if path == archive or path.is_symlink() or (path.exists() and archive.exists() and path.samefile(archive)):
        raise ValueError("Destination invalide")
    return path


def connect(path):
    db = sqlite3.connect(path, timeout=0.15)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        if db.execute("PRAGMA user_version").fetchone()[0] or db.execute("SELECT 1 FROM sqlite_schema").fetchone():
            check_rotation_schema(db)
        if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise sqlite3.DatabaseError
        db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("PRAGMA user_version").fetchone()[0]:
                if db.execute("SELECT 1 FROM sqlite_schema").fetchone():
                    raise InvalidBackup("Base non reconnue")
                for statement in ROTATION_SCHEMA:
                    db.execute(statement)
                db.execute("PRAGMA user_version=1")
            check_rotation_schema(db)
        db.row_factory = sqlite3.Row
        return db
    except Exception:
        db.close()
        raise


def observe(db, rows, observed, *, season=None, source):
    batch = set()
    for row in rows:
        event = row["event"]
        bounds = tuple(datetime.fromisoformat(row[k]).astimezone(timezone.utc).isoformat(timespec="microseconds")
                       for k in ("startTime", "endTime"))
        batch.add((row.get("slotId"), event.get("id"), event["mode"], event.get("modeId"),
                   event["map"], *bounds))
    if not batch:
        raise ValueError("Lot vide")
    groups = Counter(item[:5] for item in batch)
    with db:
        db.execute("BEGIN IMMEDIATE")
        segment = db.execute("SELECT * FROM coverage ORDER BY first_seen DESC LIMIT 1").fetchone()
        if segment and observed <= segment["last_seen"]:
            return False  # Un seul lot validé par instant de collecte.
        if not segment or observed - segment["last_seen"] > MAX_GAP:
            db.execute("INSERT INTO coverage VALUES (?,?,1)", (observed, observed))
        else:
            db.execute("UPDATE coverage SET last_seen=?, batches=batches+1 WHERE first_seen=?",
                       (observed, segment["first_seen"]))
        for item in batch:
            slot, key, mode, mid, name, start, end = item
            lookup = """SELECT * FROM occurrence WHERE slot IS ? AND event_id IS ? AND mode=? AND mode_id IS ?
                        AND name=? AND season IS ? AND source=? AND """
            params = (*item[:5], season, source)
            candidates = db.execute(lookup + "start=? UNION " + lookup + "end=?",
                                    (*params, start, *params, end)).fetchall()
            match = next((r for r in candidates if (r["start"], r["end"]) == (start, end)), None)
            if (not match and slot is not None and key is not None and groups[item[:5]] == 1
                    and len(candidates) == 1 and segment and candidates[0]["last_seen"] == segment["last_seen"]
                    and observed - segment["last_seen"] <= MAX_GAP):
                old = candidates[0]
                delta = abs(datetime.fromisoformat(start) - datetime.fromisoformat(old["start"]))
                if delta.total_seconds() <= 900:
                    match = old
                    db.execute("INSERT INTO revision VALUES (?,?,?,?)",
                               (old["id"], observed, old["start"], old["end"]))
            if match:
                db.execute("UPDATE occurrence SET last_seen=?,start=?,end=? WHERE id=?",
                           (observed, start, end, match["id"]))
            else:
                db.execute("""INSERT INTO occurrence
                    (slot,event_id,mode,mode_id,name,start,end,season,first_seen,last_seen,source)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (*item, season, observed, observed, source))
    return True


def record(archive, rows, observed):
    try:
        with closing(connect(history_path(archive))) as db:
            observe(db, rows, observed, source="supercell/v1/events/rotation")
    except Exception:
        # Le cache validé est déjà publié. Isoler même une erreur inattendue.
        LAST_FAILURE[archive] = int(time())
        logging.getLogger("uvicorn.error").warning("Historique des rotations indisponible.")


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%d/%m/%Y %H:%M UTC") if value else "—"


def summary(archive):
    result = {"Dernière erreur d’écriture depuis le démarrage": stamp(LAST_FAILURE.get(archive))}
    try:
        path = history_path(archive)
        if not path.exists():
            return result | {"Historique": "Absent"}
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=.1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            check_rotation_schema(db)
            count, slots, first, last = db.execute(
                "SELECT count(*),count(DISTINCT slot),min(first_seen),max(last_seen) FROM occurrence").fetchone()
            gaps, batches = db.execute("SELECT count(*),sum(batches) FROM coverage").fetchone()
            return result | {"Occurrences": count, "Slots distincts": slots, "Lots": batches or 0,
                             "Première observation": stamp(first), "Dernier lot écrit": stamp(last),
                             "Interruptions terminées": max(0, gaps-1),
                             "Silence supérieur à 30 min": "Oui" if last and time()-last > MAX_GAP else "Non",
                             "Taille SQLite (Kio)": db.execute("PRAGMA page_count").fetchone()[0]
                             * db.execute("PRAGMA page_size").fetchone()[0] // 1024}
    except (OSError, sqlite3.Error, ValueError, OverflowError):
        return result | {"Historique": "Lecture impossible"}
