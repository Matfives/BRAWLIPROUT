"""Écritures Esport. Les rôles sportifs ne participent jamais à l'autorisation."""
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from time import time
from unicodedata import normalize
from urllib.parse import urlsplit

from fastapi import HTTPException

from app import accounts
from app.config import ConfigurationError, load_player_tag, normalize_tag, withdrawn
from app.sqlite_backup import (COACH_INDEXES, COACH_TABLES, ESPORT_INDEXES, ESPORT_TABLES,
                               InvalidBackup, verify_coach, verify_esport)

ROLES = {"captain": "Capitaine", "starter": "Titulaire", "substitute": "Remplaçant", "coach": "Coach"}
DAY = 86400
MAX_REQUESTS = 50
NOT_FOUND = "Organisation ou élément introuvable."


def migrate(db):
    """Appeler dans une transaction IMMEDIATE, une fois les tables comptes disponibles."""
    try:
        if not verify_esport(db):
            for sql in (*ESPORT_TABLES.values(), *ESPORT_INDEXES.values()):
                db.execute(sql)
        if not verify_coach(db):
            for sql in (*COACH_TABLES.values(), *COACH_INDEXES.values()):
                db.execute(sql)
    except InvalidBackup as error:
        raise sqlite3.DatabaseError("Migration Esport impossible") from error


def actor(db, session, now):
    if not session or not db.execute(
        """SELECT 1 FROM brawliprout_sessions
           WHERE token_hash=? AND account_id=? AND expires_at>?""",
        (accounts._digest(session.token), session.account.id, now),
    ).fetchone():
        raise HTTPException(403, "Session expirée.")
    return session.account.id


@contextmanager
def transaction(path, session):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        now = int(time())
        user = actor(db, session, now)
        migrate(db)
        yield db, user, now


def audit(db, user, org, action, now, target=None):
    return db.execute("""INSERT INTO esport_audit(actor_id,org_id,event,happened_at,target_id)
                  VALUES(?,?,?,?,?)""", (user, org, action, now, target)).lastrowid


def scheduled(db):
    tags = {row[0] for row in db.execute(
        "SELECT DISTINCT primary_tag FROM brawliprout_accounts WHERE primary_tag IS NOT NULL")}
    try:
        tags.add(load_player_tag())
    except ConfigurationError:
        pass
    return {tag for tag in tags if not withdrawn(tag)}


def field(form, key, size, required=False):
    value = form.get(key, "").strip()
    if (required and not value) or len(value) > size or any(
        ord(c) < 32 and c not in "\r\n" for c in value
    ):
        raise HTTPException(422, "Champ manquant, trop long ou invalide.")
    return value


def valid_link(value):
    if not value.isascii() or "\\" in value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(re.fullmatch(
            r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", url.netloc))
    except ValueError:
        return False


def details(form, *, roster=False):
    visibility = form.get("visibility", "private")
    if visibility not in ("private", "public"):
        raise HTTPException(422, "Visibilité invalide.")
    base = (field(form, "name", 64, True), field(form, "description", 500), visibility)
    if roster:
        return (*base, field(form, "category", 40))
    links = field(form, "links", 700).splitlines()
    if len(links) > 4 or not all(valid_link(link) for link in links):
        raise HTTPException(422, "Indique jusqu’à quatre liens HTTPS valides, un par ligne.")
    return (*base, field(form, "region", 48), "\n".join(links))


def organization(db, slug, user):
    row = db.execute("""SELECT o.*, EXISTS(SELECT 1 FROM esport_admins a
                        WHERE a.org_id=o.id AND a.account_id=?) AS delegated
                        FROM esport_organizations o WHERE slug=?""", (user, slug)).fetchone()
    if not row:
        raise HTTPException(404, NOT_FOUND)
    owner = user is not None and row["owner_id"] == user
    manager = owner or bool(row["delegated"])
    if row["owner_id"] is None or (not manager and (row["visibility"] != "public" or row["archived_at"])):
        raise HTTPException(404, NOT_FOUND)
    return row, owner, manager


def _reserve(path, session, action):
    # Compter également les essais infructueux, y compris les recherches de pseudo.
    with accounts._write_accounts(path) as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time())
        user = actor(db, session, now)
        limits = {f"esport:{user}": 120}
        if action in ("create", "invite", "request"):
            limits[f"esport:{action}:{user}"] = {"create": 5, "invite": 15, "request": 20}[action]
        if accounts._reserve_attempts(db, limits, now):
            raise HTTPException(429, "Trop de tentatives. Réessaie dans 15 minutes.")


def change(path, session, slug, form):
    action = form.get("action")
    _reserve(path, session, action)
    with transaction(path, session) as (db, user, now):
        if action in ("archive", "archive_roster", "remove", "demote", "revoke", "accept", "request"):
            if form.get("confirm") != "yes":
                raise HTTPException(422, "Confirme cette action pour continuer.")
        if slug is None:
            if action == "accept":
                return _accept(db, user, now, form.get("invite"))
            if action != "create":
                raise HTTPException(422, "Action inconnue.")
            slug = secrets.token_hex(8)
            org = db.execute("""INSERT INTO esport_organizations
                (slug,owner_id,created_at,updated_at,name,description,visibility,region,links)
                VALUES(?,?,?,?,?,?,?,?,?)""", (slug, user, now, now, *details(form))).lastrowid
            audit(db, user, org, action, now)
            return f"/esport/o/{slug}"

        row, owner, manager = organization(db, slug, user)
        if not manager:
            raise HTTPException(403, "Accès réservé à la gestion de cette organisation.")
        if row["archived_at"]:
            raise HTTPException(409, "Cette organisation est archivée.")
        org = row["id"]
        target = None
        if action in ("edit", "archive", "invite", "revoke", "demote"):
            if not owner:
                raise HTTPException(403, "Action réservée au propriétaire.")
            if action == "edit":
                db.execute("""UPDATE esport_organizations SET name=?,description=?,visibility=?,region=?,links=?
                              WHERE id=?""", (*details(form), org))
            elif action == "archive":
                db.execute("UPDATE esport_organizations SET archived_at=? WHERE id=?", (now, org))
                db.execute("UPDATE esport_rosters SET archived_at=? WHERE org_id=? AND archived_at IS NULL",
                           (now, org))
                db.execute("""UPDATE esport_invites SET revoked_at=? WHERE org_id=?
                              AND revoked_at IS NULL AND accepted_at IS NULL""", (now, org))
            else:
                target = _permissions(db, org, user, action, form, now)
        elif action == "create_roster":
            if db.execute("SELECT COUNT(*) FROM esport_rosters WHERE org_id=?", (org,)).fetchone()[0] >= 50:
                raise HTTPException(409, "Limite de 50 rosters atteinte.")
            target = db.execute("""INSERT INTO esport_rosters(org_id,created_at,name,description,visibility,category)
                                   VALUES(?,?,?,?,?,?)""", (org, now, *details(form, roster=True))).lastrowid
        else:
            roster = db.execute("""SELECT id FROM esport_rosters WHERE id=? AND org_id=? AND archived_at IS NULL""",
                                (form.get("roster"), org)).fetchone()
            if not roster:
                raise HTTPException(404, NOT_FOUND)
            target = roster[0]
            if action == "archive_roster":
                db.execute("UPDATE esport_rosters SET archived_at=? WHERE id=?", (now, target))
            elif action == "edit_roster":
                db.execute("""UPDATE esport_rosters SET name=?,description=?,visibility=?,category=? WHERE id=?""",
                           (*details(form, roster=True), target))
            else:
                target = _member(db, target, action, form, now)
        db.execute("UPDATE esport_organizations SET updated_at=? WHERE id=?", (now, org))
        event_id = audit(db, user, org, action, now, target)
        if action in ("add", "role"):
            db.execute("INSERT INTO coach_roles(audit_id,member_id,role) VALUES(?,?,?)",
                       (event_id, target, form["role"]))
        url = f"/esport/o/{slug}"
        if action in ("edit_roster", "add", "remove", "role", "request"):
            return f"{url}/rosters/{roster[0]}"
        return f"{url}/rosters/{target}" if action == "create_roster" else url


def _permissions(db, org, user, action, form, now):
    if action == "invite":
        key = normalize("NFKC", field(form, "username", 32, True)).casefold()
        account = db.execute("""SELECT id FROM brawliprout_accounts WHERE username_key=? AND id!=?
                                AND id NOT IN (SELECT account_id FROM esport_admins WHERE org_id=?)""",
                             (key, user, org)).fetchone()
        if not account:
            raise HTTPException(422, "Ce compte ne peut pas être invité.")
        db.execute("""UPDATE esport_invites SET revoked_at=? WHERE org_id=? AND expires_at<=?
                      AND accepted_at IS NULL AND revoked_at IS NULL""", (now, org, now))
        return db.execute("INSERT INTO esport_invites(org_id,account_id,expires_at) VALUES(?,?,?)",
                          (org, account[0], now + 7 * DAY)).lastrowid
    if action == "revoke":
        result = db.execute("""UPDATE esport_invites SET revoked_at=? WHERE org_id=? AND id=?
                               AND accepted_at IS NULL AND revoked_at IS NULL RETURNING id""",
                            (now, org, form.get("invite"))).fetchone()
    else:
        result = db.execute("DELETE FROM esport_admins WHERE org_id=? AND account_id=? RETURNING account_id",
                            (org, form.get("account"))).fetchone()
    if not result:
        raise HTTPException(404, NOT_FOUND)
    return result[0]


def _accept(db, user, now, invite):
    row = db.execute("""UPDATE esport_invites SET accepted_at=? WHERE id=? AND account_id=?
                        AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>?
                        AND org_id IN (SELECT id FROM esport_organizations WHERE archived_at IS NULL
                                       AND owner_id IS NOT NULL) RETURNING org_id,id""",
                     (now, invite, user, now)).fetchone()
    if not row:
        raise HTTPException(409, "Invitation indisponible ou expirée.")
    org = row[0]
    db.execute("INSERT INTO esport_admins VALUES(?,?)", (org, user))
    db.execute("UPDATE esport_organizations SET updated_at=? WHERE id=?", (now, org))
    audit(db, user, org, "accept", now, row[1])
    return "/esport/mes-organisations"


def _member(db, roster, action, form, now):
    role = form.get("role")
    if action in ("add", "role") and role not in ROLES:
        raise HTTPException(422, "Rôle sportif invalide.")
    if action == "add":
        if db.execute("SELECT COUNT(*) FROM esport_members WHERE roster_id=? AND left_at IS NULL",
                      (roster,)).fetchone()[0] >= 50:
            raise HTTPException(409, "Limite de 50 membres atteinte.")
        raw, staff = field(form, "tag", 32), field(form, "staff", 48) or None
        if bool(raw) == bool(staff) or (staff and role != "coach"):
            raise HTTPException(422, "Indique un tag ou, pour un coach sans tag, un pseudo seul.")
        try:
            tag = normalize_tag(raw) if raw else None
        except ConfigurationError:
            raise HTTPException(422, "Tag invalide.") from None
        if withdrawn(tag):
            raise HTTPException(422, "Profil indisponible.")
        key = normalize("NFKC", staff).casefold() if staff else None
        return db.execute("""INSERT INTO esport_members(roster_id,player_tag,staff_name,staff_key,role,joined_at)
                             VALUES(?,?,?,?,?,?)""", (roster, tag, staff, key, role, now)).lastrowid
    member = db.execute("SELECT * FROM esport_members WHERE id=? AND roster_id=? AND left_at IS NULL",
                        (form.get("member"), roster)).fetchone()
    if not member or withdrawn(member["player_tag"]):
        raise HTTPException(404, NOT_FOUND)
    mid = member["id"]
    if action == "remove":
        db.execute("UPDATE esport_members SET left_at=? WHERE id=?", (now, mid))
    elif action == "role" and member["player_tag"]:
        db.execute("UPDATE esport_members SET role=? WHERE id=?", (role, mid))
    elif action == "request" and member["player_tag"]:
        if member["requested_at"] or member["player_tag"] in scheduled(db):
            raise HTTPException(409, "Suivi déjà actif ou demandé.")
        count = db.execute("""SELECT COUNT(*) FROM esport_members m JOIN esport_rosters r ON r.id=m.roster_id
                              WHERE r.org_id=(SELECT org_id FROM esport_rosters WHERE id=?)
                              AND m.requested_at>?""", (roster, now - DAY)).fetchone()[0]
        if count >= MAX_REQUESTS:
            raise HTTPException(429, "Limite de demandes de cette organisation atteinte pour 24 h.")
        db.execute("UPDATE esport_members SET requested_at=? WHERE id=?", (now, mid))
    else:
        raise HTTPException(422, "Action invalide pour ce membre.")
    return mid
