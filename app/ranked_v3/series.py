"""Construction chronologique des séries. Aucun identifiant officiel dans le schéma validé."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from app.api_values import as_dict, integer_or_none, text_or
from app.battle_stats import battle_outcome, brawler_picks
from app.battle_time import parse_battle_time
from app.config import ConfigurationError, normalize_tag, withdrawn
from app.presentation import battle_mode

RANKED_START = datetime(2024, 3, 4, tzinfo=timezone.utc)
TRANSITION = timedelta(seconds=30)
BREAK = timedelta(minutes=6)


@dataclass(frozen=True, slots=True)
class Context:
    season: int | None = None
    elo: int | None = None
    boundary: int = 0
    low_bracket: bool = False
    profile_version: int = 0


@dataclass(frozen=True, slots=True)
class Round:
    at: datetime | None
    mode: str
    arena: str
    hero: int | None
    allies: tuple[int, ...]
    foes: tuple[int, ...]
    result: str
    seconds: int
    context: Context
    signature: tuple = ()


@dataclass(frozen=True, slots=True)
class Series:
    rounds: tuple[Round, ...]
    kind: str = ""
    score: str = ""
    outcome: str = ""
    reason: str = ""

    @property
    def confidence(self):
        return "Reconstitution probable" if self.kind else "Non résolue"


def normalize(item, tag, context, names):
    battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
    at = parse_battle_time(item.get("battleTime"))
    mode = battle_mode(battle, event)
    arena = text_or(event.get("map"), "")
    ident = integer_or_none(event.get("id"))
    duration = integer_or_none(battle.get("duration")) or 0
    teams = battle.get("teams")
    members = {}
    sides = []
    valid = isinstance(teams, list) and len(teams) == 2
    for team in teams if valid else ():
        if not isinstance(team, list) or len(team) != 3:
            valid = False
            break
        side = []
        for participant in team:
            raw = as_dict(participant)
            try:
                player = normalize_tag(text_or(raw.get("tag"), ""))
            except ConfigurationError:
                valid = False
                break
            pick = as_dict(raw.get("brawler"))
            key = integer_or_none(pick.get("id"))
            if not key or key < 1 or player in members or withdrawn(player):
                valid = False
                break
            names.setdefault(key, text_or(pick.get("name"), ""))
            members[player] = key
            side.append((player, key))
        sides.append(tuple(sorted(side)))
    hero = members.get(tag)
    allies = foes = signature = ()
    if valid and hero:
        if (tag, hero) not in sides[0]:
            sides.reverse()
        allies, foes = (tuple(sorted(key for _, key in side)) for side in sides)
        if at and at >= RANKED_START and mode and (arena or (ident and ident > 0)):
            signature = (battle["type"], mode, arena, ident, *sides,
                         context.season, context.boundary, context.profile_version)
    elif not hero:
        for key, name in brawler_picks(battle, tag):
            if key:
                hero = int(key)
                names.setdefault(hero, name)
                break
    return Round(at, mode, arena, hero, allies, foes, battle_outcome(battle, event),
                 duration, context, signature)


def consistent_times(rows):
    # Même convention (début OU fin) sur toute la série.
    def compatible(left, right, duration):
        gap = right.at - left.at
        return (0 < duration <= BREAK.total_seconds() and gap <= BREAK
                and 0 <= gap.total_seconds() - duration <= TRANSITION.total_seconds())

    return any(all(compatible(left, right, (left if start else right).seconds)
                   for left, right in zip(rows, rows[1:])) for start in (True, False))


def resolve(block):
    """Valider le bloc entier avant de compter une quelconque série."""
    rows = tuple(replace(r, signature=()) for r in block)
    first = rows[0]
    if not block[0].signature:
        return [Series(rows, reason="Identifiants ou contexte incomplets")]
    if len(rows) == 1 and first.context.low_bracket and first.result in ("victory", "defeat"):
        return [Series(rows, "BO1", "1–0" if first.result == "victory" else "0–1", first.result)]
    if any(r.context.low_bracket for r in rows):
        return [Series(rows, reason="Format incertain à ce rang")]
    if any(r.result == "unknown" for r in rows):
        return [Series(rows, reason="Résultat manquant")]
    complete = []
    start = wins = losses = 0
    for i, row in enumerate(rows):
        wins += row.result == "victory"
        losses += row.result == "defeat"
        if max(wins, losses) == 2:
            if not consistent_times(rows[start:i+1]):
                return [Series(rows, reason="Durée manquante ou interruption possible")]
            complete.append(Series(rows[start:i+1], "BO3", f"{wins}–{losses}", row.result))
            start = i+1
            wins = losses = 0
    if start != len(rows):
        return [Series(rows, reason="Séquence incomplète ou ambiguë")]
    return complete


def reconstruct(ordered):
    """Flux SQLite ordonné. None signale une partie étrangère au Classé."""
    block = []
    for row in ordered:
        if block and (not row or not row.signature or row.signature != block[-1].signature
                      or row.at - block[-1].at > BREAK):
            yield from resolve(block)
            block = []
        if row:
            block.append(row)
    if block:
        yield from resolve(block)
