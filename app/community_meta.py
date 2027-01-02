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
from math import sqrt
from pathlib import Path
from threading import Lock

from app.api_values import as_dict, integer_or_none, text_or
from app.battle_stats import BattleResults, battle_outcome
from app.battle_time import parse_battle_time
from app.battle_types import TROPHY_MODES, is_trophy_battle, trophy_battle_mode
from app.brawler_catalog import brawler_catalog, brawler_display_name, brawler_name_key, catalog_names
from app.config import ConfigurationError, normalize_tag, withdrawn
from app.presentation import present_mode
from app.trophy_map_stats import MODE_LABELS

PERIODS = {"1": "24 heures", "7": "7 jours", "30": "30 jours"}
SUPPORTED_MODES = TROPHY_MODES - {"duels", "showdown"}
MIN_GAMES = 30
MIN_PLAYERS = 5
MIN_PERSONAL = 10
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
        return Observation(tuple(sorted(seen)), mode, arena_key(map_id, name), name,
                           source, brawler, battle_outcome(battle, event))


@dataclass(slots=True)
class Sample:
    games: int = 0
    decisive_games: int = 0
    outcomes: Counter = field(default_factory=Counter)
    personal: dict[str, Counter] = field(default_factory=dict)
    contributors: set[str] = field(default_factory=set)

    def record(self, picks):
        self.games += 1
        decisive = False
        for pick in picks:
            self.outcomes[pick.outcome] += 1
            if pick.source not in self.personal:
                self.personal[pick.source] = Counter()
            self.personal[pick.source][pick.outcome] += 1
            if pick.outcome in ("victory", "defeat"):
                decisive = True
                if len(self.contributors) < MIN_PLAYERS:
                    self.contributors.add(pick.source)
        self.decisive_games += decisive


@dataclass(slots=True)
class Bucket:
    games: int = 0
    samples: dict[str, Sample] = field(default_factory=lambda: defaultdict(Sample))


@dataclass(slots=True)
class Snapshot:
    at: datetime
    buckets: dict[tuple[int, str, str], Bucket] = field(default_factory=lambda: defaultdict(Bucket))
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
            bucket = snapshot.buckets[band, first.mode, first.arena]
            bucket.games += 1
            by_brawler = defaultdict(list)
            for pick in picks:
                by_brawler[pick.brawler].append(pick)
            for key, choices in by_brawler.items():
                bucket.samples[key].record(choices)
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
    """Borne basse de Wilson utilisée seulement pour ordonner les choix éligibles."""
    n = results.decisive
    p, z = results.victories / n, 1.96
    correction = z**2 / n
    return (p + correction / 2 - z * sqrt((p * (1 - p) + correction / 4) / n)) / (1 + correction)


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    games: int
    decisive_games: int
    community: BattleResults
    personal: BattleResults
    eligible: bool

    @property
    def gap(self):
        if self.personal.decisive and self.community.decisive:
            return self.personal.winrate - self.community.winrate

    @property
    def score(self):
        return _wilson(self.community) if self.eligible else 0

    @property
    def recommended(self):
        return (self.eligible and self.personal.decisive >= MIN_PERSONAL
                and self.personal.winrate > 50 and self.community.winrate > 50)


def _row(key, samples, tag):
    outcomes, personal, contributors = Counter(), Counter(), set()
    games = decisive = 0
    for sample in samples:
        games += sample.games
        decisive += sample.decisive_games
        outcomes.update(sample.outcomes)
        personal.update(sample.personal.get(tag, {}))
        contributors.update(sample.contributors)
    return Row(key, brawler_display_name(int(key), f"Brawler #{key}"), games, decisive,
               BattleResults.from_counts(outcomes), BattleResults.from_counts(personal),
               decisive >= MIN_GAMES and len(contributors) >= MIN_PLAYERS)


def _ranking(buckets, brawler, tag):
    selected = defaultdict(list)
    games = 0
    for bucket in buckets:
        games += bucket.games
        for key, sample in bucket.samples.items():
            selected[key].append(sample)

    # Le filtre brawler masque des lignes sans changer la population de référence.
    total = sum(s.outcomes.total() for samples in selected.values() for s in samples)
    rows = [_row(key, samples, tag) for key, samples in selected.items() if not brawler or brawler == key]
    rows.sort(key=lambda r: (not r.eligible, -r.score, -r.games, r.name, r.key))
    advice = sorted((r for r in rows if r.recommended),
                    key=lambda r: r.score + _wilson(r.personal), reverse=True)[:3]
    return dict(rows=rows, games=games, picks=total, advice=advice)


def report(snapshot, period, mode="", arena="", brawler="", tag=None):
    modes, names = {}, {}
    buckets = []
    for (band, kind, place), bucket in snapshot.buckets.items():
        modes[kind] = MODE_LABELS.get(kind) or present_mode(kind)
        for key in bucket.samples:
            if key not in names:
                names[key] = brawler_display_name(int(key), f"Brawler #{key}")
        if band <= int(period) and (not mode or kind == mode) and (not arena or place == arena):
            buckets.append(bucket)
    return dict(_ranking(buckets, brawler, tag),
                modes=modes, maps=snapshot.maps.copy(), names=names, as_of=snapshot.at,
                periods=PERIODS, min_games=MIN_GAMES, min_players=MIN_PLAYERS,
                min_personal=MIN_PERSONAL)


def page(snapshot, rotations, period, mode, arena, brawler, tag):
    if snapshot is None:
        return {"unavailable": True}
    data = report(snapshot, period, mode, arena, brawler, tag)
    fresh = (rotations["updated"] and not rotations["error"]
             and rotations["now"] - rotations["updated"] < rotations["ttl"])
    live = {}
    for card in rotations["cards"]:
        if not fresh or card["status"] != "live" or card["mode"] not in SUPPORTED_MODES:
            continue
        key = arena_key(card["map_id"], card["name"])
        kind = card["mode"]
        data["maps"].setdefault(key, card["name"])
        data["modes"].setdefault(kind, card["label"])
        buckets = [snapshot.buckets.get((int(days), kind, key)) for days in PERIODS if int(days) <= int(period)]
        local = _ranking(filter(None, buckets), brawler, tag)
        choice = next(iter(local["advice"]), None)
        if not choice:
            choice = next((r for r in local["rows"] if r.eligible and r.community.winrate > 50), None)
        live[kind, key] = dict(card, arena=key, games=local["games"], choice=choice)
    duplicates = Counter(data["maps"].values())
    for key, name in data["maps"].items():
        if duplicates[name] > 1:
            suffix = "sans ID" if key.startswith("name:") else "#" + key
            data["maps"][key] = f"{name} · {suffix}"
    for field, value in (("modes", mode), ("maps", arena), ("names", brawler)):
        options = data[field]
        if value and value not in options:
            options[value] = "Indisponible sur la période"
        data[field] = dict(sorted(options.items(), key=lambda pair: pair[1].casefold()))
    return dict(data, live=live.values(), period=period, selected_mode=mode, arena=arena,
                brawler=brawler, personalized=bool(tag))
