"""Instantané compact, sans JSON ni tags des autres joueurs dans le cache."""

from bisect import bisect_left, bisect_right
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
import json
import os
import sqlite3
from threading import Lock
from time import monotonic

from app.api_values import as_dict
from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_time import parse_battle_time
from app.brawler_catalog import brawler_display_name
from app.config import normalize_tag
from app.game_images import DIVISIONS, LEAGUES, rank_info

from .analysis import options, summary
from .series import Context, normalize, reconstruct

PROFILE_WINDOW = timedelta(minutes=30)
_locks = [Lock() for _ in range(16)]


@dataclass(frozen=True, slots=True)
class Sample:
    at: datetime
    rank: str
    elo: int | None
    season: int | None


def rank_order(name):
    league, _, division = rank_info(name)[0].partition(" ")
    tiers = list(LEAGUES.values())
    if league not in tiers:
        return -1
    return tiers.index(league)*4 + (DIVISIONS.index(division)+1 if division in DIVISIONS else 0)


class Timeline:
    def __init__(self, rows):
        self.samples = []
        self.edges = []
        self.changes = []
        for start, end, rank, elo, season in rows:
            if self.samples and self.samples[-1].season != season:
                self.edges.append(datetime.fromisoformat(start))
            if self.samples and (self.samples[-1].rank, self.samples[-1].elo) != (rank, elo):
                self.changes.append(datetime.fromisoformat(start))
            for stamp in sorted({start, end}):
                self.samples.append(Sample(datetime.fromisoformat(stamp), rank, elo, season))
        self.dates = [p.at for p in self.samples]
        peak = max(self.samples, key=lambda p: rank_order(p.rank), default=None)
        self.best = rank_info(peak.rank)[0] if peak and rank_order(peak.rank) >= 0 else ""

    def context(self, at, previous):
        if at is None:
            return Context()
        boundary = bisect_right(self.edges, at)
        version = bisect_right(self.changes, at)
        i = bisect_left(self.dates, at)
        if not i or i == len(self.samples):
            return Context(boundary=boundary, profile_version=version)
        before, after = self.samples[i-1:i+1]
        if (before.season is None or before.season != after.season
                or after.at - before.at > PROFILE_WINDOW):
            return Context(boundary=boundary, profile_version=version)
        fresh = previous is None or before.at > previous
        elo = before.elo if fresh else None
        low = fresh and all(
            p.elo is not None and 0 <= p.elo < 3000 and 0 <= rank_order(p.rank) < 12
            for p in (before, after)
        )
        return Context(before.season, elo, boundary, low, version)


def _rounds(db, tag, timeline, names):
    previous = None
    # La clé primaire élimine les doublons à l’écriture. Lire aussi les autres
    # types pour éviter de réunir deux manches de part et d’autre d’une partie.
    rows = db.execute("""
        SELECT payload FROM battles WHERE player_tag=? ORDER BY battle_time, battle_key
    """, (tag,))
    for (payload,) in rows:
        try:
            item = as_dict(json.loads(payload))
        except (ValueError, TypeError) as error:
            raise sqlite3.DatabaseError("Entrée de journal illisible") from error
        if as_dict(item.get("battle")).get("type") not in RANKED_BATTLE_TYPES:
            yield None
            continue
        at = parse_battle_time(item.get("battleTime"))
        yield normalize(item, tag, timeline.context(at, previous), names)
        previous = at


@lru_cache(maxsize=3)
def _load(path, tag, version, withdrawals):
    names = {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        timeline = Timeline(db.execute("""
            SELECT recorded_at,last_seen,rank_name,elo,season
            FROM ranked_profile_points WHERE player_tag=? ORDER BY recorded_at
        """, (tag,)) if "ranked_profile_points" in tables else [])
        groups = tuple(reconstruct(_rounds(db, tag, timeline, names))) if "battles" in tables else ()
    labels = {key: brawler_display_name(key, name or f"Brawler #{key}") for key, name in names.items()}
    return groups, timeline, labels, options(groups, labels), summary(groups)


def _version(path):
    try:
        info = path.stat()
        return info.st_mtime_ns, info.st_size, info.st_ino
    except FileNotFoundError:
        return None


def snapshot(path, tag):
    path = path.resolve()
    if not path.is_file():
        return (), Timeline([]), {}, options((), {}), summary(())
    with _locks[hash(tag) % len(_locks)]:
        version = (_version(path), _version(path.with_name(path.name+"-wal")), int(monotonic()//300))
        return _load(path, normalize_tag(tag), version, os.getenv("BRAWL_WITHDRAWN_TAGS", ""))
