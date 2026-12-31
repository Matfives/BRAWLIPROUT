"""Détection exploratoire sur observations fictives, sans liaison avec le site."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Estimate:
    era: str
    slot: int
    start: int
    duration: int
    symbol: tuple
    period: int


def symbol(row):
    return row["mode"], row["mode_id"], row["event_id"] if row["event_id"] is not None else row["name"]


def predict(db, era, slot, now):
    if slot is None:
        return None
    run = db.execute("SELECT * FROM coverage ORDER BY first_seen DESC LIMIT 1").fetchone()
    if not run or not 0 <= now - run["last_seen"] <= 900:
        return None
    rows = db.execute("""SELECT * FROM occurrence WHERE era=? AND slot=? AND start<=?
                         AND first_seen>=? ORDER BY start DESC LIMIT 64""",
                      (era, slot, now, run["first_seen"])).fetchall()
    if not rows or rows[0]["end"] <= now or now - rows[0]["last_seen"] > 900:
        return None
    if db.execute('''SELECT 1 FROM occurrence WHERE era=? AND slot=? AND start>?
                     AND start<=? AND first_seen<=? LIMIT 1''',
                  (era, slot, now, rows[0]["end"], now)).fetchone():
        return None  # Créneau déjà annoncé ou chevauchement connu.
    duration = rows[0]["end"] - rows[0]["start"]
    sequence = []
    boundary = rows[0]["end"]
    for row in rows:
        if row["special"] or row["end"] != boundary or row["end"] - row["start"] != duration:
            break
        sequence.append(symbol(row))
        boundary = row["start"]
    # Du plus récent au plus ancien. Deux cycles et une confirmation partielle.
    for p in range(1, (len(sequence) - 1) // 2 + 1):
        if sequence[:p+1] == sequence[p:2*p+1]:
            return Estimate(era, slot, rows[0]["end"], duration, sequence[p-1], p)
    return None


def verdict(estimate, row):
    if estimate is None:
        return "insufficient"
    if row["era"] != estimate.era or row["special"]:
        return "invalidated"
    if row["slot"] != estimate.slot or row["start"] != estimate.start:
        return "unobserved"
    return "correct" if (estimate.symbol, estimate.duration) == (
        symbol(row), row["end"] - row["start"]) else "incorrect"
