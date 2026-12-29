"""Intervalles historiques et clé préliminaire de rapprochement Esport."""
from dataclasses import dataclass
from typing import Protocol

from app.battle_participants import player_teammates
from app.battle_time import parse_battle_time
from app.config import withdrawn


@dataclass(frozen=True)
class Membership:
    tag: str
    start: int
    end: int | None


def history(db, org_id, roster_id, *, since=0, until=2**63-1, limit=None):
    """Après autorisation du roster. Intervalle UTC [entrée, sortie ou archivage[."""
    for index, (tag, start, left, archived, closed) in enumerate(db.execute("""
        SELECT m.player_tag,m.joined_at,m.left_at,r.archived_at,o.archived_at
        FROM esport_members m JOIN esport_rosters r ON r.id=m.roster_id
        JOIN esport_organizations o ON o.id=r.org_id
        WHERE r.org_id=? AND r.id=? AND o.owner_id IS NOT NULL AND m.player_tag IS NOT NULL
          AND m.joined_at<=? AND (m.left_at IS NULL OR m.left_at>?)
          AND (r.archived_at IS NULL OR r.archived_at>?)
          AND (o.archived_at IS NULL OR o.archived_at>?)
        ORDER BY m.joined_at,m.id LIMIT ?
    """, (org_id, roster_id, until, since, since, since, limit + 1 if limit is not None else -1))):
        if limit is not None and index >= limit:
            raise OverflowError("Historique trop volumineux")
        if not withdrawn(tag):
            yield Membership(tag, start, min((v for v in (left, archived, closed) if v is not None), default=None))


def role_changes(db, member_id, limit=8):
    """Chaque changement V1.1/V1.2 sans preuve de rôle coupe aussi la série connue."""
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='coach_roles'").fetchone():
        return []
    return db.execute("""
        SELECT a.happened_at,h.role FROM esport_audit a
        LEFT JOIN coach_roles h ON h.audit_id=a.id AND h.member_id=a.target_id
        WHERE a.target_id=? AND a.event IN ('add','role')
        ORDER BY a.id DESC LIMIT ?
    """, (member_id, limit)).fetchall()


def players_at(intervals, stamp):
    return frozenset(m.tag for m in intervals if m.start <= stamp and
                     (m.end is None or stamp < m.end) and not withdrawn(m.tag))


def common_candidate(entry, tag, intervals):
    """Clé candidate indépendante du point de vue. La validation métier reste à faire."""
    when = parse_battle_time(entry.get("battleTime"))
    battle, event = entry.get("battle"), entry.get("event")
    if not when or not isinstance(battle, dict) or not isinstance(event, dict):
        return None
    mode, location = battle.get("mode"), event.get("id")
    if not isinstance(mode, str) or not mode or type(location) is not int:
        return None
    players = players_at(intervals, when.timestamp())
    team = frozenset(player_teammates(battle, tag)) | {tag}
    if tag not in players or len(team & players) < 2:
        return None
    return when, location, mode, team


class RosterStatistics(Protocol):
    """Fournisseur futur, borné à une période et aux appartenances autorisées."""

    def individual(self, membership: Membership, start: int, end: int) -> dict: ...
    def collective(self, memberships: list[Membership], start: int, end: int) -> dict: ...
