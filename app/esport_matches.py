"""Attribution prudente des perspectives conservées, sans journaliser les participants."""
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby

from app.api_values import as_dict, integer_or_none, text_or
from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_stats import BattleResults, battle_outcome
from app.battle_time import parse_battle_time
from app.battle_types import SHOWDOWN_FORMATS, is_trophy_battle, trophy_battle_mode
from app.config import ConfigurationError, normalize_tag, withdrawn
from app.esport_history import players_at
from app.showdown_placements import showdown_rank

KINDS = {"trophy": "Trophées", "rank": "Classé"}
FORMATS = {
    **dict.fromkeys(("gemGrab", "brawlBall", "bounty", "heist", "hotZone", "knockout",
                     "wipeout", "basketBrawl", "volleyBrawl", "siege", "brawlArena"), (2, 3)),
    **dict.fromkeys(("gemGrab5V5", "brawlBall5V5", "knockout5V5", "wipeout5V5"), (2, 5)),
    "duoShowdown": (5, 2), "trioShowdown": (4, 3),
}
REASONS = {
    "payload": "Journal illisible, trop volumineux ou date incohérente",
    "format": "Solo, duel ou format non pris en charge",
    "kind": "Type de partie non reconnu ou hors compétition",
    "event": "Événement absent ou modes incompatibles",
    "teams": "Équipes incomplètes, doublon ou profil indisponible",
    "alone": "Moins de deux membres dans la même équipe",
    "ambiguous": "Attribution incertaine ou perspectives incompatibles",
}


@dataclass(frozen=True, slots=True)
class Match:
    when: datetime
    kind: str
    mode: str
    event_id: int
    arena: str
    outcome: str
    players: tuple[str, ...]
    picks: tuple[tuple[str, int], ...]
    sources: int


@dataclass(slots=True)
class Perspective:
    source: str
    kind: str
    subtype: str
    mode: str
    event_id: int
    arena: str
    teams: tuple[tuple[str, ...], ...]
    side: tuple[str, ...]
    outcome: str
    rank: int | None
    picks: dict[str, int]

    @property
    def key(self):
        # L'instant UTC est déjà fixé par le groupe de lecture.
        return self.subtype, self.mode, self.event_id, self.teams


def _perspective(source, when, payload):
    try:
        entry = as_dict(json.loads(payload))
    except (ValueError, TypeError, RecursionError):
        return "payload"
    if parse_battle_time(entry.get("battleTime")) != when:
        return "payload"
    battle, event = as_dict(entry.get("battle")), as_dict(entry.get("event"))
    mode = trophy_battle_mode(battle, event)
    if mode not in FORMATS:
        return "format"
    raw_mode = text_or(battle.get("mode"), "")
    event_id = integer_or_none(event.get("id"))
    if not event_id or event_id < 1 or (raw_mode not in ("", "unknown", mode) and
                                      not (raw_mode == "showdown" and mode in SHOWDOWN_FORMATS)):
        return "event"
    subtype = battle.get("type")
    if subtype in RANKED_BATTLE_TYPES:
        kind = "rank"
    elif is_trophy_battle(entry):
        kind = "trophy"
    else:
        return "kind"

    teams = battle.get("teams")
    sides, size = FORMATS[mode]
    if not isinstance(teams, list) or len(teams) != sides:
        return "teams"
    seen, groups, picks = set(), [], {}
    for team in teams:
        if not isinstance(team, list) or len(team) != size:
            return "teams"
        members = []
        for player in team:
            raw = text_or(as_dict(player).get("tag"), "")
            try:
                tag = normalize_tag(raw)
            except ConfigurationError:
                return "teams"
            if len(tag) > 33 or tag in seen or withdrawn(tag):
                return "teams"
            seen.add(tag)
            members.append(tag)
            pick = integer_or_none(as_dict(player.get("brawler")).get("id"))
            if pick and 0 < pick < 2**31 and not player.get("brawlers"):
                picks[tag] = pick
        groups.append(tuple(sorted(members)))
    if source not in seen:
        return "teams"
    side = next(team for team in groups if source in team)
    rank = showdown_rank(battle, SHOWDOWN_FORMATS[mode]) if mode in SHOWDOWN_FORMATS else None
    arena = text_or(event.get("map"), "")
    if len(arena) > 100 or not arena.isprintable():
        arena = ""
    return Perspective(source, kind, subtype, mode, event_id, arena, tuple(sorted(groups)), side,
                       battle_outcome(battle, event), rank, picks)


def _other_candidate(side, stamp, rivals):
    seen = set()
    for tag in side:
        here = {rid for rid, start, end in rivals.get(tag, ()) if start <= stamp and
                (end is None or stamp < end)}
        if seen & here:
            return True
        seen.update(here)
    return False


def _combine(when, views, active, rivals):
    first = views[0]
    players = tuple(tag for tag in first.side if tag in active)
    if len(players) < 2:
        return "alone"
    if (any(tag in active for team in first.teams if team != first.side for tag in team)
            or _other_candidate(first.side, when.timestamp(), rivals)):
        return "ambiguous"
    outcomes = {v.outcome for v in views}
    ranks = {v.rank for v in views if v.rank is not None}
    maps = {v.arena for v in views if v.arena}
    if (len(outcomes - {"unknown"}) > 1 or len(ranks) > 1 or len(maps) > 1
            or any(v.side != first.side for v in views)):
        return "ambiguous"
    # Une sélection contradictoire invalide la composition. Une sélection manquante
    # empêche seulement de créditer le brawler en question.
    picks = []
    for side in first.teams:
        for tag in side:
            ids = {v.picks.get(tag) for v in views}
            if len(ids - {None}) > 1:
                return "ambiguous"
            if tag in players and None not in ids:
                picks.append((tag, first.picks[tag]))
    return Match(when, first.kind, first.mode, first.event_id, next(iter(maps), ""),
                 first.outcome if len(outcomes) == 1 else "unknown", players, tuple(picks), len(views))


def results(matches):
    return BattleResults.from_counts(Counter(m.outcome for m in matches))


def attribute(rows, intervals, rivals, personal=None):
    """Entrées triées par date. Chaque ligne est exclue ou affectée à une unique partie."""
    excluded, matches = Counter(), []
    for stamp, simultaneous in groupby(rows, key=lambda row: row[0]):
        when = parse_battle_time(stamp)
        if not when:
            excluded["payload"] += sum(1 for _ in simultaneous)
            continue
        active = players_at(intervals, when.timestamp())
        buckets, keys_by_tag, invalid = defaultdict(list), defaultdict(set), set()
        for _, tag, payload in simultaneous:
            view = _perspective(tag, when, payload)
            if isinstance(view, str):
                excluded[view] += 1
                invalid.add(tag)
                continue
            buckets[view.key].append(view)
            for team in view.teams:
                for participant in team:
                    keys_by_tag[participant].add(view.key)
        for key, views in buckets.items():
            # Deux rencontres disjointes à la même seconde sont possibles. Un joueur
            # commun à deux signatures incompatibles rend les deux incertaines.
            if any(len(keys_by_tag[tag]) > 1 or tag in invalid for team in views[0].teams for tag in team):
                excluded["ambiguous"] += len(views)
                continue
            match = _combine(when, views, active, rivals)
            if personal is not None and match != "ambiguous":
                for view in views:
                    personal[view.kind, view.source][view.outcome] += 1
            if isinstance(match, str):
                excluded[match] += len(views)
            else:
                matches.append(match)
    return matches, excluded
