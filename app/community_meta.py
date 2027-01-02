"""Méta des journaux à trophées. Lecture seule, sans dépendance au collecteur."""

import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from threading import Lock

from app.api_values import as_dict, integer_or_none, text_or
from app.battle_stats import BattleResults, battle_outcome
from app.battle_time import parse_battle_time
from app.battle_types import TROPHY_MODES, is_trophy_battle, trophy_battle_mode
from app.brawler_catalog import brawler_catalog, brawler_display_name, brawler_name_key, catalog_names
from app.config import ConfigurationError, normalize_tag, withdrawn
from app.meta_score import (
    MIN_GAMES, MIN_PERSONAL, MIN_PLAYERS, TIERS, Row, Weighted, exclusion, trophy_tier, wilson_lower,
)
from app.presentation import present_mode
from app.trophy_map_stats import MODE_LABELS

PERIODS = {"1": "24 heures", "7": "7 jours", "30": "30 jours"}
SUPPORTED_MODES = TROPHY_MODES - {"duels", "showdown"}
TTL = timedelta(minutes=10)
PAGE_SIZE = 512
READ_PAGE = """
    SELECT battle_time, rowid, player_tag, payload FROM battles
    WHERE battle_time >= ? AND battle_time <= ? AND (battle_time, rowid) > (?, ?) AND rowid <= ?
    ORDER BY battle_time, rowid LIMIT ?
"""


def _pages(path, start, end):
    # Fermer le curseur avant le décodage JSON pour laisser passer les écritures.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='battles'").fetchone():
            return
        # Une ancienne sauvegarde sans index ne doit pas répéter un tri par page.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='battles_played_at'").fetchone():
            yield from db.execute("""
                SELECT battle_time, rowid, player_tag, payload FROM battles
                WHERE battle_time BETWEEN ? AND ? ORDER BY battle_time, rowid
            """, (start, end))
            return
        last = db.execute("SELECT MAX(rowid) FROM battles").fetchone()[0]
        stamp, row = start, 0
        while True:
            batch = db.execute(READ_PAGE, (stamp, end, stamp, row, last, PAGE_SIZE)).fetchall()
            yield from batch
            if len(batch) < PAGE_SIZE:
                break
            stamp, row = batch[-1][:2]


@lru_cache(maxsize=1)
def _aliases():
    names = defaultdict(set)
    for key in brawler_catalog():
        for name in catalog_names(int(key)):
            names[brawler_name_key(name)].add(key)
    return {name: next(iter(ids)) for name, ids in names.items() if len(ids) == 1}


def arena_key(map_id, name):
    return str(map_id) if map_id else "name:" + name.casefold()


@dataclass(frozen=True, slots=True)
class Observation:
    players: tuple[str, ...]
    mode: str
    arena: str
    name: str
    source: str
    brawler: str
    outcome: str
    trophies: int | None


def _observation(source, when, payload):
    try:
        item = as_dict(json.loads(payload))
    except (ValueError, TypeError, RecursionError):
        return
    if parse_battle_time(item.get("battleTime")) != when or not is_trophy_battle(item):
        return
    battle, event = item["battle"], as_dict(item.get("event"))
    mode = trophy_battle_mode(battle, event)
    name = text_or(event.get("map"), "")
    map_id = integer_or_none(event.get("id"))
    if (mode not in SUPPORTED_MODES or not name or len(name) > 100 or not name.isprintable()
            or map_id is not None and map_id >= 2**31):
        return

    # Les équipes peuvent être inversées selon le journal. Le MVP répète un joueur.
    teams = battle.get("teams")
    players = battle.get("players")
    if isinstance(teams, list):
        if not teams or not all(isinstance(team, list) and team for team in teams):
            return
        players = [player for team in teams for player in team]
    if not isinstance(players, list) or not 2 <= len(players) <= 12:
        return
    seen = set()
    own = None
    for player in players:
        try:
            tag = normalize_tag(text_or(as_dict(player).get("tag"), ""))
        except ConfigurationError:
            return
        if len(tag) > 33 or tag in seen or withdrawn(tag):
            return
        seen.add(tag)
        if tag == source:
            own = player
    if not own or own.get("brawlers"):
        return
    pick = as_dict(own.get("brawler"))
    key = integer_or_none(pick.get("id"))
    if key is None:
        brawler = _aliases().get(brawler_name_key(text_or(pick.get("name"), "")))
    else:
        brawler = str(key) if 0 < key < 2**31 else None
    if brawler:
        # Compteur de cette sélection uniquement. Aucun rapprochement avec le profil.
        trophies = integer_or_none(pick.get("trophies"))
        if trophies is not None and not 0 <= trophies < 2**63:
            trophies = None
        return Observation(tuple(sorted(seen)), mode, arena_key(map_id, name), name,
                           source, brawler, battle_outcome(battle, event), trophies)


@dataclass(slots=True)
class Sample:
    games: int = 0
    decisive_games: int = 0
    outcomes: Counter = field(default_factory=Counter)
    personal: dict[str, Counter] = field(default_factory=dict)
    weighted: Weighted = field(default_factory=Weighted)

    def record(self, picks):
        self.games += 1
        self.weighted.record(picks)
        decisive = False
        for pick in picks:
            self.outcomes[pick.outcome] += 1
            if pick.source not in self.personal:
                self.personal[pick.source] = Counter()
            self.personal[pick.source][pick.outcome] += 1
            if pick.outcome in ("victory", "defeat"):
                decisive = True
        self.decisive_games += decisive


@dataclass(slots=True)
class Bucket:
    games: int = 0
    samples: dict[str, Sample] = field(default_factory=lambda: defaultdict(Sample))

    def record(self, picks):
        self.games += 1
        by_brawler = defaultdict(list)
        for pick in picks:
            by_brawler[pick.brawler].append(pick)
        for key, choices in by_brawler.items():
            self.samples[key].record(choices)


@dataclass(slots=True)
class Snapshot:
    at: datetime
    buckets: dict[tuple[str, int, str, str], Bucket] = field(default_factory=lambda: defaultdict(Bucket))
    maps: dict[str, str] = field(default_factory=dict)


def build_snapshot(path: Path, now: datetime) -> Snapshot:
    snapshot = Snapshot(now)
    bounds = [(int(days), now - timedelta(days=int(days))) for days in PERIODS]
    start = bounds[-1][1].isoformat(timespec="microseconds")
    rows = _pages(path, start, now.isoformat(timespec="microseconds"))
    for stamp, group in groupby(rows, key=lambda row: row[0]):
        when = parse_battle_time(stamp)
        if not when or not bounds[-1][1] <= when <= now:
            continue
        band = next(days for days, since in bounds if when >= since)
        matches = defaultdict(list)
        for _, _, source, payload in group:
            pick = _observation(source, when, payload)
            if pick:
                matches[pick.players].append(pick)
        # Deux listes qui se chevauchent à cet instant signalent une attribution ambiguë.
        occurrences = Counter(tag for roster in matches for tag in roster)
        for roster, picks in matches.items():
            first = picks[0]
            if (any(occurrences[tag] != 1 for tag in roster)
                    or len({p.source for p in picks}) != len(picks)
                    or any((p.mode, p.arena) != (first.mode, first.arena) for p in picks)):
                continue
            snapshot.maps[first.arena] = first.name
            # L'ensemble conserve les inconnus et déduplique aussi les matchs multi-tranches.
            snapshot.buckets["", band, first.mode, first.arena].record(picks)
            tiers = defaultdict(list)
            for pick in picks:
                if pick.trophies is not None:
                    tiers[trophy_tier(pick.trophies)].append(pick)
            for tier, choices in tiers.items():
                snapshot.buckets[tier, band, first.mode, first.arena].record(choices)
    return snapshot


class MetaCache:
    """Un instantané par processus, indépendant des filtres et des sessions."""

    def __init__(self):
        self._lock = Lock()
        self._key = None
        self._snapshot = None

    def read(self, path: Path, now: datetime) -> Snapshot:
        with self._lock:
            if not path.is_file():
                self._snapshot = None
                return Snapshot(now)
            key = path, path.stat().st_ino, os.getenv("BRAWL_WITHDRAWN_TAGS", "")
            if (self._key != key or self._snapshot is None
                    or not timedelta(0) <= now - self._snapshot.at < TTL):
                self._snapshot = build_snapshot(path, now)
                self._key = key
            return self._snapshot


cache = MetaCache()


def _wilson(results):
    return wilson_lower(results.victories / results.decisive, results.decisive)


def _row(key, samples, tag, total_weight, coverage):
    outcomes, personal = Counter(), Counter()
    weighted = Weighted()
    games = decisive = 0
    for sample in samples:
        games += sample.games
        decisive += sample.decisive_games
        outcomes.update(sample.outcomes)
        if tag in sample.personal:
            personal.update(sample.personal[tag])
        weighted.add(sample.weighted)
    raw = BattleResults.from_counts(outcomes)
    usage = weighted.total / total_weight if weighted.known else None
    return Row(key, brawler_display_name(int(key), f"Brawler #{key}"), games, decisive, raw,
               BattleResults.from_counts(personal), weighted, usage, exclusion(weighted, raw, coverage))


def _ranking(buckets, brawler, tag):
    selected = defaultdict(list)
    games = total = known = 0
    weight = 0
    for bucket in buckets:
        games += bucket.games
        for key, sample in bucket.samples.items():
            total += sample.outcomes.total()
            known += sample.weighted.known
            weight += sample.weighted.total
            if not brawler or brawler == key:
                selected[key].append(sample)

    # Le filtre brawler préserve les deux dénominateurs d'usage.
    rows = [_row(key, samples, tag, weight, known / total) for key, samples in selected.items()]
    rows.sort(key=lambda r: (not r.eligible, -(r.score or 0), -r.games, r.name, r.key))
    top = [r for r in rows if r.eligible][:3]
    advice = sorted((r for r in rows if r.recommended),
                    key=lambda r: r.score / 100 + _wilson(r.personal), reverse=True)[:3]
    return dict(rows=rows, games=games, picks=total, known=known, weight=weight, advice=advice,
                top=top, filtered=bool(brawler))


class Rankings:
    """Regroupements d'une requête. Chaque repli de mode est calculé une seule fois."""

    def __init__(self, snapshot, period, tier="", brawler="", tag=None):
        self.brawler = brawler
        self.tag = tag
        self._results = {}
        self.groups = defaultdict(list)
        for (level, band, mode, arena), bucket in snapshot.buckets.items():
            if level == tier and band <= int(period):
                self.groups[mode, arena].append(bucket)
                self.groups[mode, ""].append(bucket)
                self.groups["", arena].append(bucket)
                self.groups["", ""].append(bucket)

    def get(self, mode, arena):
        key = mode, arena
        if key not in self._results:
            self._results[key] = _ranking(self.groups[key], self.brawler, self.tag)
        return self._results[key]

    def choices(self, mode, arena):
        local = self.get(mode, arena)
        if mode and arena and not local["top"]:
            wider = self.get(mode, "")
            if wider["top"]:
                return dict(wider, fallback=True, local_games=local["games"])
        return dict(local, fallback=False, local_games=local["games"])


def report(snapshot, period, mode="", arena="", brawler="", tag=None, tier=""):
    return Rankings(snapshot, period, tier, brawler, tag).get(mode, arena)


def live_cards(rotations):
    if (not rotations["updated"] or rotations["error"]
            or rotations["now"] - rotations["updated"] >= rotations["ttl"]):
        return []
    return [card for card in rotations["cards"]
            if card["status"] == "live" and card["mode"] in SUPPORTED_MODES]


def attach_choices(cards, rankings):
    for card in cards:
        key = arena_key(card["map_id"], card["name"])
        card["arena"] = key
        card["meta"] = rankings.choices(card["mode"], key)


def page(snapshot, rotations, period, mode, arena, brawler, tag, tier=""):
    if snapshot is None:
        return {"unavailable": True}
    rankings = Rankings(snapshot, period, tier, brawler, tag)
    data = rankings.get(mode, arena).copy()
    modes, names, maps = {}, {}, snapshot.maps.copy()
    for (level, _, kind, _), bucket in snapshot.buckets.items():
        if level:
            continue
        modes[kind] = MODE_LABELS.get(kind) or present_mode(kind)
        for key in bucket.samples:
            if key not in names:
                names[key] = brawler_display_name(int(key), f"Brawler #{key}")

    live = {}
    for card in live_cards(rotations):
        key = arena_key(card["map_id"], card["name"])
        kind = card["mode"]
        maps.setdefault(key, card["name"])
        modes.setdefault(kind, card["label"])
        if (not mode or mode == kind) and (not arena or arena == key):
            live[kind, key] = card
    attach_choices(live.values(), rankings)
    selected_card = live.get((mode, arena))
    data.update(modes=modes, names=names, maps=maps, place_name=maps.get(arena))
    duplicates = Counter(maps.values())
    for key, name in maps.items():
        if duplicates[name] > 1:
            suffix = "sans ID" if key.startswith("name:") else "#" + key
            maps[key] = f"{name} · {suffix}"
    for field, value in (("modes", mode), ("maps", arena), ("names", brawler)):
        options = data[field]
        if value and value not in options:
            options[value] = "Indisponible sur la période"
        data[field] = dict(sorted(options.items(), key=lambda pair: pair[1].casefold()))
    return dict(data, live=sorted(live.values(), key=lambda c: c["end"]), selected_card=selected_card,
                analysis=rankings.choices(mode, arena), period=period, selected_mode=mode, arena=arena,
                brawler=brawler, personalized=bool(tag), tier=tier, tiers=TIERS, periods=PERIODS,
                min_games=MIN_GAMES, min_players=MIN_PLAYERS, min_personal=MIN_PERSONAL,
                as_of=snapshot.at, now=rotations["now"], ttl=rotations["ttl"], updated=rotations["updated"])
