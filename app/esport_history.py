"""Contrats internes pour V1.2. Aucun accès HTTP ou calcul de classement."""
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


def history(db, org_id, roster_id):
    """Après autorisation du roster. Intervalle UTC [entrée, sortie ou archivage[."""
    for tag, start, left, archived in db.execute("""
        SELECT m.player_tag,m.joined_at,m.left_at,r.archived_at
        FROM esport_members m JOIN esport_rosters r ON r.id=m.roster_id
        JOIN esport_organizations o ON o.id=r.org_id
        WHERE r.org_id=? AND r.id=? AND o.owner_id IS NOT NULL AND m.player_tag IS NOT NULL
        ORDER BY m.joined_at,m.id
    """, (org_id, roster_id)):
        if not withdrawn(tag):
            yield Membership(tag, start, left if left is not None else archived)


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
