"""Prototype hors application, à exécuter sur une archive fictive uniquement."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta

from app.api_values import as_dict
from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_stats import BattleResults, battle_outcome, brawler_choices, brawler_key, brawler_picks
from app.battle_types import is_trophy_battle
from app.config import normalize_tag

PERIODS = {"7": 7, "30": 30, "90": 90, "all": None}
CANDIDATE_LIMIT = 2000
PAYLOAD_LIMIT = 32768
RECENT_LIMIT = 10

# L'index de clé primaire fournit à la fois la recherche par joueur et l'ordre temporel.
# Seules les clés canoniques horodatées produites par battle_archive._record sont retenues.
SELECT = """
    SELECT battle_time, CASE WHEN length(CAST(payload AS BLOB)) <= ? THEN payload END
    FROM battles
    WHERE player_tag = ? AND battle_key >= ? AND battle_key <= ?
    ORDER BY battle_key DESC
    LIMIT ?
"""


def report(path, tag, mode, map_id, period, ladder, now):
    if ladder not in ("trophies", "ranked") or type(map_id) is not int or map_id <= 0:
        raise ValueError("Le type de compétition et l’identifiant sont requis.")
    days = PERIODS[period]
    lower = now - timedelta(days=days) if days else None
    earliest = "time:" + (lower.isoformat(timespec="microseconds") if lower else "")
    latest = "time:" + now.isoformat(timespec="microseconds")
    tag = normalize_tag(tag)
    params = (PAYLOAD_LIMIT, tag, earliest, latest, CANDIDATE_LIMIT + 1)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        plan = [line[-1] for line in db.execute("EXPLAIN QUERY PLAN " + SELECT, params)]
        candidates = db.execute(SELECT, params).fetchall()

    counts = Counter()
    matches = []
    skipped = 0
    for date, payload in candidates[:CANDIDATE_LIMIT]:
        try:
            item = as_dict(json.loads(payload))
        except (ValueError, TypeError, RecursionError):
            skipped += 1
            continue
        battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
        if event.get("mode") != mode or type(event.get("id")) is not int or event["id"] != map_id:
            continue
        eligible = battle.get("type") in RANKED_BATTLE_TYPES if ladder == "ranked" else is_trophy_battle(item)
        if eligible:
            outcome = battle_outcome(battle, event)
            counts[outcome] += 1
            matches.append((date, outcome, brawler_picks(battle, tag)))

    names, aliases = brawler_choices(picks for _, _, picks in matches)
    by_brawler = defaultdict(Counter)
    for _, outcome, picks in matches:
        for key in {brawler_key(key, name, aliases) for key, name in picks}:
            by_brawler[key][outcome] += 1
    return dict(results=BattleResults.from_counts(counts),
                brawlers={key: (names[key], BattleResults.from_counts(result)) for key, result in by_brawler.items()},
                recent=matches[:RECENT_LIMIT], truncated=len(candidates) > CANDIDATE_LIMIT,
                examined=min(len(candidates), CANDIDATE_LIMIT), unreadable=skipped, plan=plan)
