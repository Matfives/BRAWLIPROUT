"""Lectures Esport, sans appel réseau ni changement du profil principal."""
from contextlib import closing
import sqlite3
from time import time

from fastapi import HTTPException

from app.config import withdrawn
from app.esport_beta import LABELS
from app.esport_history import role_changes
from app.esport import NOT_FOUND, actor, organization, scheduled, valid_link
from app.presentation import integer_or_none, prestige_level_total
from app.sqlite_backup import open_read_only

PAGE_SIZE = 20


def directory(path, session, mine, page):
    data = dict(organizations=[], invites=[], mine=mine, page=page, more=False)
    if not path.is_file():
        return data
    with closing(open_read_only(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='esport_organizations'").fetchone():
            return data
        now = int(time())
        if mine:
            user = actor(db, session, now)
            data["invites"] = db.execute("""
                SELECT i.id,o.name,i.expires_at,u.username FROM esport_invites i
                JOIN esport_organizations o ON o.id=i.org_id JOIN brawliprout_accounts u ON u.id=o.owner_id
                WHERE i.account_id=? AND i.expires_at>? AND i.accepted_at IS NULL
                AND i.revoked_at IS NULL AND o.archived_at IS NULL ORDER BY i.expires_at
            """, (user, now)).fetchall()
            condition = """(owner_id=:user OR id IN
                           (SELECT org_id FROM esport_admins WHERE account_id=:user))"""
        else:
            user = None
            condition = "visibility='public' AND archived_at IS NULL"
        rows = db.execute(f"""SELECT name,slug,visibility,region,description,archived_at,owner_id=:user AS owned
                              FROM esport_organizations WHERE owner_id IS NOT NULL AND {condition}
                              ORDER BY id DESC LIMIT :amount OFFSET :offset""",
                          dict(user=user, amount=PAGE_SIZE+1, offset=(page-1)*PAGE_SIZE)).fetchall()
        data.update(organizations=rows[:PAGE_SIZE], more=len(rows) > PAGE_SIZE)
        return data


def administrators(db, org):
    return db.execute("""SELECT a.id,a.username FROM esport_admins p JOIN brawliprout_accounts a
                         ON a.id=p.account_id WHERE p.org_id=? ORDER BY a.username_key""", (org,)).fetchall()


def profile(collector, tag):
    snapshot = collector.latest(tag)
    raw = snapshot.profile if snapshot else None
    if not raw:
        return None
    rank = raw.get("rankedRankName")
    if not isinstance(rank, str) or not rank.strip():
        level = integer_or_none(raw.get("rankedRank"))
        rank = f"Rang {level}" if level is not None else ""
    return dict(name=raw.get("name"), trophies=integer_or_none(raw.get("trophies")),
                prestige=prestige_level_total(raw), rank=rank, fetched=snapshot.fetched_at)


def members(db, roster, collector, tracked=None, counts=None):
    result = []
    decisions = {}
    if tracked is not None and db.execute("SELECT 1 FROM sqlite_schema WHERE name='coach_admissions'").fetchone():
        decisions = {mid: (state, revision) for mid, state, revision in db.execute("""
            SELECT d.member_id,d.state,d.revision FROM esport_members m
            JOIN coach_admissions d ON d.member_id=m.id WHERE m.roster_id=? AND m.left_at IS NULL
        """, (roster,))}
    for row in db.execute("""SELECT id,player_tag,staff_name,role,requested_at,joined_at FROM esport_members
                             WHERE roster_id=? AND left_at IS NULL ORDER BY id""", (roster,)):
        tag = row["player_tag"]
        if withdrawn(tag):
            continue
        member = dict(id=row["id"], tag=tag, staff=row["staff_name"], role=row["role"])
        if tracked is not None and counts is None:
            member["changes"] = role_changes(db, row["id"])
        if tag:
            member["profile"] = profile(collector, tag)
            if tracked is not None:
                state, revision = decisions.get(row["id"], ("pending", 0))
                member.update(tracked=tag in tracked, requested=row["requested_at"], state=state,
                              review=LABELS[state], revision=revision)
            if counts is not None:
                member["memberships"] = counts.get(tag, 0)
        result.append(member)
    return result


def detail(collector, session, slug, roster_id=None):
    path = collector.archive_path
    if not path.is_file():
        raise HTTPException(404, NOT_FOUND)
    with closing(open_read_only(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='esport_organizations'").fetchone():
            raise HTTPException(404, NOT_FOUND)
        now = int(time())
        user = actor(db, session, now) if session else None
        org, owner, manager = organization(db, slug, user)
        data = dict(org=org, owner=owner, manager=manager, editable=manager and not org["archived_at"],
                    links=[link for link in org["links"].splitlines() if valid_link(link)])
        rosters = db.execute("""SELECT * FROM esport_rosters WHERE org_id=?
                                AND (? OR (visibility='public' AND archived_at IS NULL))
                                ORDER BY archived_at IS NOT NULL,id""", (org["id"], manager)).fetchall()
        if roster_id is not None:
            roster = next((r for r in rosters if r["id"] == roster_id), None)
            if not roster:
                raise HTTPException(404, NOT_FOUND)
            data.update(roster=roster, editable=data["editable"] and not roster["archived_at"],
                        members=members(db, roster_id, collector, scheduled(db) if manager else None))
        else:
            data.update(rosters=rosters)
            if owner:
                data.update(admins=administrators(db, org["id"]), invites=db.execute("""
                    SELECT i.id,a.username,i.expires_at FROM esport_invites i
                    JOIN brawliprout_accounts a ON i.account_id=a.id WHERE i.org_id=?
                    AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>? ORDER BY expires_at
                """, (org["id"], now)).fetchall())
        return data

def choices(path, session):
    if not path.is_file():
        return []
    with closing(open_read_only(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        user = actor(db, session, int(time()))
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='esport_organizations'").fetchone():
            return []
        return db.execute("""
            SELECT o.name AS org,o.slug,r.name,r.id FROM esport_organizations o
            JOIN esport_rosters r ON r.org_id=o.id
            WHERE o.owner_id IS NOT NULL AND o.archived_at IS NULL AND r.archived_at IS NULL
              AND (o.owner_id=? OR o.id IN (SELECT org_id FROM esport_admins WHERE account_id=?))
            ORDER BY o.name,o.id,r.name,r.id LIMIT 501
        """, (user, user)).fetchall()
