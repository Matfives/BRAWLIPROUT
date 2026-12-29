"""Supervision Esport et état de la simulation privée."""
from fastapi import HTTPException

from app.admin_access import admin_granted
from app.esport_beta import LABELS, TRANSITIONS, bound_admin_query, budget
from app.config import withdrawn
from app.esport import DAY, MAX_REQUESTS, NOT_FOUND, audit, scheduled, transaction
from app.esport_views import PAGE_SIZE, administrators, members

STATES = {"all": "Tous les états", "active": "Actives", "inactive": "Inactives",
          "archived": "Archivées", "anomaly": "À vérifier", "pending": "Suivi en attente"}
VISIBILITY = {"all": "Toutes", "public": "Publiques", "private": "Privées"}

# Une organisation orpheline est gelée, y compris si un ancien binaire a effacé son propriétaire.
SUMMARY = """
WITH summary AS (
    SELECT o.id,o.name,o.slug,o.visibility,o.updated_at,u.username,o.region,
           o.archived_at IS NOT NULL OR o.owner_id IS NULL AS archived,
           o.owner_id IS NULL AS orphan,
           count(DISTINCT r.id) AS rosters,
           count(DISTINCT CASE WHEN r.archived_at IS NULL THEN r.id END) AS running,
           sum(CASE WHEN r.archived_at IS NULL AND m.player_tag IS NOT NULL THEN 1 ELSE 0 END) AS players,
           sum(CASE WHEN r.archived_at IS NULL AND o.archived_at IS NULL AND o.owner_id IS NOT NULL
                     AND m.requested_at IS NOT NULL AND d.state IS NULL AND NOT tracked(m.player_tag) THEN 1 ELSE 0 END) AS pending,
           max(CASE WHEN m.player_tag=:tag THEN 1 ELSE 0 END) AS match_tag
    FROM esport_organizations o LEFT JOIN brawliprout_accounts u ON u.id=o.owner_id
    LEFT JOIN esport_rosters r ON r.org_id=o.id
    LEFT JOIN esport_members m ON m.roster_id=r.id AND m.left_at IS NULL AND visible(m.player_tag)
    LEFT JOIN coach_admissions d ON d.member_id=m.id
    GROUP BY o.id
), flags AS (
    SELECT *, NOT archived AND updated_at<=:cutoff AS inactive,
           orphan OR (NOT archived AND (running=0 OR players=0)) AS anomaly
    FROM summary
)
"""
FILTER = """
WHERE (:visibility='all' OR visibility=:visibility)
AND (:state='all' OR (:state='active' AND NOT archived AND NOT inactive)
     OR (:state='inactive' AND inactive) OR (:state='archived' AND archived)
     OR (:state='anomaly' AND anomaly) OR (:state='pending' AND pending>0))
AND (:query='' OR instr(fold(name),:query)>0 OR instr(slug,:query)>0
     OR instr(fold(username),:query)>0 OR match_tag)
"""


ACTIVE_PLAYERS = """
    SELECT m.player_tag,count(*) AS memberships,count(m.requested_at) FILTER(WHERE d.state IS NULL) AS requests,
           count(*) FILTER(WHERE d.state='approved') AS authorized,
           count(*) FILTER(WHERE d.state='denied') AS denied,
           count(*) FILTER(WHERE d.state='suspended') AS suspended
    FROM esport_members m JOIN esport_rosters r ON r.id=m.roster_id
    JOIN esport_organizations o ON o.id=r.org_id
    LEFT JOIN coach_admissions d ON d.member_id=m.id
    WHERE m.left_at IS NULL AND r.archived_at IS NULL AND o.archived_at IS NULL
      AND o.owner_id IS NOT NULL AND m.player_tag IS NOT NULL AND visible(m.player_tag)
"""


def overview(collector, session, fields):
    query = fields.get("query", "").strip()
    state, visibility = fields.get("state", "all"), fields.get("visibility", "all")
    page = fields.get("page", "1")
    if (len(query) > 80 or state not in STATES or visibility not in VISIBILITY
            or not page.isascii() or not page.isdecimal() or len(page) > 7 or int(page) < 1):
        raise HTTPException(422, "Filtres invalides.")
    with transaction(collector.archive_path, session) as (db, user, now):
        tracked = _authorize(db, user)
        params = dict(query=query.casefold(), tag=query.upper() if query.startswith("#") else None,
                      state=state, visibility=visibility, cutoff=now - 30*DAY)
        # Matérialiser la synthèse une seule fois, même si le filtre ne renvoie aucune ligne.
        params.update(amount=PAGE_SIZE, requested=int(page))
        result = db.execute(SUMMARY + """
            , stats AS (
                SELECT count(*) AS organizations, count(*) FILTER(WHERE archived) AS archives,
                       count(*) FILTER(WHERE inactive) AS inactive, count(*) FILTER(WHERE anomaly) AS anomalies,
                       coalesce(sum(rosters),0) AS rosters,coalesce(sum(pending),0) AS pending FROM flags
            ), filtered AS (SELECT * FROM flags """ + FILTER + """),
            pagination AS (
                SELECT count(*) AS total, max(1,(count(*)+:amount-1)/:amount) AS pages FROM filtered
            ), selection AS (
                SELECT * FROM filtered ORDER BY updated_at DESC,id DESC LIMIT :amount
                OFFSET (SELECT (min(pages,:requested)-1)*:amount FROM pagination)
            )
            SELECT stats.organizations,stats.archives,stats.inactive AS inactive_count,stats.anomalies,
                   stats.rosters AS roster_count,stats.pending AS pending_count,pagination.*,selection.*
            FROM stats CROSS JOIN pagination LEFT JOIN selection ON true
            ORDER BY selection.updated_at DESC,selection.id DESC
        """, params).fetchall()
        first = result[0]
        total, pages = first["total"], first["pages"]
        page = min(int(page), pages)
        totals = dict(organizations=first["organizations"], archives=first["archives"],
                      inactive=first["inactive_count"], anomalies=first["anomalies"],
                      rosters=first["roster_count"], pending=first["pending_count"])
        rows = result if total else []
        stats = db.execute("""
            SELECT count(*) AS players,count(*) FILTER(WHERE memberships>1) AS multiple,
                   count(*) FILTER(WHERE tracked(player_tag)) AS covered,
                   count(*) FILTER(WHERE requests>0 AND NOT tracked(player_tag) AND authorized=0) AS extra,
                   coalesce(sum(authorized),0) AS authorized,coalesce(sum(denied),0) AS denied,
                   coalesce(sum(suspended),0) AS suspended
            FROM (""" + ACTIVE_PLAYERS + " GROUP BY m.player_tag)").fetchone()
        audit(db, user, None, "admin_list", now)
        for row in rows:
            audit(db, user, row["id"], "admin_summary", now)
        return dict(totals=totals, organizations=rows, total=total, page=page, pages=pages,
                    states=STATES, visibilities=VISIBILITY, state=state, visibility=visibility,
                    query=query, unique=stats["players"], multiple=stats["multiple"], stats=stats,
                    scheduled_count=len(tracked), extra=stats["extra"], beta=budget(db, collector, tracked))


def _authorize(db, user):
    # Le routeur exige déjà require_admin. Revérifier dans la transaction d'audit.
    if not admin_granted(db, user):
        raise HTTPException(403, "Accès réservé à l’administrateur.")
    bound_admin_query(db)
    tracked = scheduled(db)
    db.create_function("visible", 1, lambda tag: not withdrawn(tag))
    db.create_function("tracked", 1, lambda tag: tag in tracked)
    db.create_function("fold", 1, lambda value: (value or "").casefold())
    return tracked


def inspect(collector, session, org_id):
    with transaction(collector.archive_path, session) as (db, user, now):
        tracked = _authorize(db, user)
        org = db.execute("""SELECT o.*,u.username FROM esport_organizations o
                            LEFT JOIN brawliprout_accounts u ON u.id=o.owner_id WHERE o.id=?""",
                         (org_id,)).fetchone()
        if not org:
            raise HTTPException(404, NOT_FOUND)
        counts = {row["player_tag"]: row["memberships"] for row in db.execute(ACTIVE_PLAYERS + """
            AND m.player_tag IN (SELECT player_tag FROM esport_members
                WHERE roster_id IN (SELECT id FROM esport_rosters WHERE org_id=?) AND left_at IS NULL)
            GROUP BY m.player_tag
        """, (org_id,))}
        rosters = []
        for roster in db.execute("SELECT * FROM esport_rosters WHERE org_id=? ORDER BY id", (org_id,)):
            roster_members = members(db, roster["id"], collector, tracked, counts)
            rosters.append(dict(roster, composition=roster_members))
        used = db.execute("""SELECT count(*) FROM esport_members m JOIN esport_rosters r ON r.id=m.roster_id
                             WHERE r.org_id=? AND m.requested_at>? AND visible(m.player_tag)""",
                          (org_id, now - DAY)).fetchone()[0]
        audit(db, user, org_id, "admin_detail", now)
        return dict(org=org, admins=administrators(db, org_id), rosters=rosters,
                    used=used, limit=MAX_REQUESTS, beta=budget(db, collector, tracked),
                    labels=LABELS, transitions=TRANSITIONS)
