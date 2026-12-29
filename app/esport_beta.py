"""Simulation des admissions manuelles. Aucun accès à la planification du collecteur."""
import math
import os
from time import monotonic

from fastapi import HTTPException

from app.admin_access import admin_granted
from app.config import load_collect_interval, withdrawn
from app.esport import DAY, NOT_FOUND, audit, scheduled, transaction

LABELS = {"pending": "En attente", "approved": "Autorisée en simulation",
          "denied": "Refusée", "suspended": "Suspendue"}
TRANSITIONS = {"pending": ("approved", "denied"), "approved": ("suspended",),
               "denied": (), "suspended": ("approved", "denied")}
ACTIVE = """
    FROM esport_members m JOIN esport_rosters r ON m.roster_id=r.id
    JOIN esport_organizations o ON o.id=r.org_id
    LEFT JOIN coach_admissions d ON d.member_id=m.id
    WHERE m.requested_at IS NOT NULL AND m.left_at IS NULL AND m.player_tag IS NOT NULL
      AND r.archived_at IS NULL AND o.archived_at IS NULL AND o.owner_id IS NOT NULL
"""


def bound_admin_query(db):
    deadline = monotonic() + 1.5
    db.set_progress_handler(lambda: monotonic() > deadline, 5000)


def budget(db, collector, tracked):
    raw = os.getenv("BRAWL_ESPORT_CAPACITY", "20")
    capacity = int(raw) if raw.isascii() and raw.isdecimal() and len(raw) <= 2 else 0
    if capacity > 20:
        capacity = 0
    enabled = os.getenv("BRAWL_ESPORT_BETA") == "1"
    approved = {tag for (tag,) in db.execute(
        "SELECT DISTINCT m.player_tag " + ACTIVE + " AND d.state='approved'") if not withdrawn(tag)}
    reserved = len(approved - tracked)
    interval = collector.metrics.interval or load_collect_interval()
    last = collector.metrics.last
    errors = sum(row["failed"] for row in collector.metrics.api_summary(1))
    saturated = bool(collector.cooldown or (last and (last.error or last.failed or last.seconds and
                     last.seconds >= interval)) or interval < 1 or reserved > capacity)
    calls = reserved * 2
    return dict(enabled=enabled, capacity=capacity, reserved=reserved, errors=errors,
                free=max(0, capacity-reserved), saturated=saturated, cycle=calls,
                daily=math.ceil(calls * DAY / max(1, interval)), interval=interval,
                last_failed=last.failed if last else None)


def decide(collector, session, org_id, fields):
    if fields.keys() != {"csrf_token", "member", "decision", "revision", "confirm"} or fields["confirm"] != "yes":
        raise HTTPException(422, "Confirmation obligatoire.")
    decision = fields["decision"]
    with transaction(collector.archive_path, session) as (db, user, now):
        if not admin_granted(db, user) or os.getenv("BRAWL_ESPORT_BETA") != "1":
            raise HTTPException(403, "Décisions désactivées.")
        bound_admin_query(db)
        row = db.execute("SELECT m.id,m.player_tag,d.state,d.revision " + ACTIVE +
                         " AND m.id=? AND o.id=?", (fields["member"], org_id)).fetchone()
        if not row or withdrawn(row["player_tag"]):
            raise HTTPException(404, NOT_FOUND)
        tag = row["player_tag"]
        revision = row["revision"] or 0
        if fields["revision"] != str(revision) or decision not in TRANSITIONS[row["state"] or "pending"]:
            raise HTTPException(409, "Décision impossible ou demande modifiée. Recharge la fiche.")
        if decision == "approved":
            tracked = scheduled(db)
            plan = budget(db, collector, tracked)
            already = db.execute("SELECT 1 " + ACTIVE +
                                 " AND m.player_tag=? AND d.state='approved' LIMIT 1", (tag,)).fetchone()
            if tag in tracked:
                raise HTTPException(409, "Ce tag est déjà couvert par le suivi existant.")
            if plan["saturated"] or not plan["capacity"] or (not plan["free"] and not already):
                raise HTTPException(409, "Admissions suspendues ou capacité atteinte.")
        db.execute("""INSERT INTO coach_admissions(member_id,state,revision,updated_at) VALUES(?,?,?,?)
                      ON CONFLICT(member_id) DO UPDATE SET state=excluded.state,
                      revision=excluded.revision,updated_at=excluded.updated_at""",
                   (row["id"], decision, revision+1, now))
        audit(db, user, org_id, "beta_" + decision, now, row["id"])
