"""Laboratoire isolé. Entrée normalisée fictive uniquement, aucun client réseau."""
import sqlite3
from collections import Counter
from datetime import datetime


def connect(path):
    db = sqlite3.connect(path, timeout=3)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS occurrence(
            pk INTEGER PRIMARY KEY,
            era TEXT NOT NULL, slot INTEGER, event_id INTEGER, mode TEXT NOT NULL,
            mode_id INTEGER, name TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
            first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL,
            source TEXT NOT NULL, special INTEGER NOT NULL,
            CHECK(start < end AND first_seen <= last_seen)
        );
        CREATE INDEX IF NOT EXISTS lane ON occurrence(era,slot,start);
        CREATE TABLE IF NOT EXISTS revision(
            occurrence INTEGER, changed_at INTEGER, old_start INTEGER, old_end INTEGER,
            old_mode_id INTEGER, old_name TEXT
        );
        CREATE TABLE IF NOT EXISTS coverage(first_seen INTEGER PRIMARY KEY, last_seen INTEGER);
    """)
    return db


def utc(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.microsecond:
        raise ValueError("UTC à la seconde requise pour le laboratoire")
    return int(dt.timestamp())


def observe(db, rows, observed, era, special_slots=()):
    """Un lot atomique et chronologique. Les doublons stricts ne pèsent qu'une fois."""
    batch = set()
    for row in rows:
        event = row["event"]
        slot = row.get("slotId")
        batch.add((slot, event.get("id"), event["mode"], event.get("modeId"), event["map"],
                   utc(row["startTime"]), utc(row["endTime"]), int(slot in special_slots)))
    if not batch:
        raise ValueError("Lot vide")
    # Plusieurs fenêtres simultanées d'une même carte interdisent un rapprochement flou.
    def identity(item):
        slot, key, mode, _, name = item[:5]
        return slot, mode, key if key is not None else name

    counts = Counter(map(identity, batch))
    with db:
        db.execute("BEGIN IMMEDIATE")
        segment = db.execute("SELECT * FROM coverage ORDER BY first_seen DESC LIMIT 1").fetchone()
        if segment and observed < segment["last_seen"]:
            raise ValueError("Lot hors ordre")
        if not segment or observed - segment["last_seen"] > 900:
            db.execute("INSERT INTO coverage VALUES (?,?)", (observed, observed))
        else:
            db.execute("UPDATE coverage SET last_seen=? WHERE first_seen=?", (observed, segment[0]))
        for item in sorted(batch, key=repr):
            slot, key, mode, mid, name, start, end, special = item
            candidates = db.execute("""
                SELECT * FROM occurrence WHERE era=? AND slot IS ? AND mode=? AND event_id IS ?
                    AND (event_id IS NOT NULL OR name=?) AND special=?
                    AND start BETWEEN ? AND ? AND end>?
            """, (era, slot, mode, key, name, special, start-900, min(start+900, end-1), start)).fetchall()
            exact = [r for r in candidates if (r["start"], r["end"]) == (start, end)]
            match = exact[0] if exact else None
            if not match and counts[identity(item)] == 1 and len(candidates) == 1:
                old = candidates[0]
                if old["start"] == start or (slot is not None and observed - old["last_seen"] <= 900
                                             and old["end"] == end):
                    match = old
            if not match:
                db.execute("""INSERT INTO occurrence
                    (era,slot,event_id,mode,mode_id,name,start,end,special,first_seen,last_seen,source)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,'fixture')""", (era, *item, observed, observed))
                continue
            mid = mid if mid is not None else match["mode_id"]
            if (start, end, mid, name) != tuple(match[k] for k in ("start", "end", "mode_id", "name")):
                db.execute("INSERT INTO revision VALUES (?,?,?,?,?,?)",
                           (match["pk"], observed, match["start"], match["end"], match["mode_id"], match["name"]))
            db.execute("UPDATE occurrence SET last_seen=?,start=?,end=?,mode_id=?,name=? WHERE pk=?",
                       (observed, start, end, mid, name, match["pk"]))
