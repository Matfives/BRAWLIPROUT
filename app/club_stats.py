"""Bilans de club sur les relevés observés et les participations archivées."""

import json
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta

from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_stats import BattleResults, battle_outcome, brawler_picks
from app.accounts import read_primary_tags
from app.clubs import preferences, utcnow
from app.config import withdrawn, ConfigurationError, load_automatic_config
from app.presentation import as_dict, battle_mode, present_mode, text_or
from app.sqlite_backup import open_read_only
from app.trophy_chart import present_trophy_chart
from app.trophy_history import AccountTrophyHistory, TrophyPoint


def tables(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}


def individual_tags(path):
    tags = read_primary_tags(path)
    try:
        _, legacy = load_automatic_config()
    except ConfigurationError:
        legacy = None
    if legacy:
        tags.add(legacy)
    return tags


def club_admin(path):
    tags = preferences(path)
    unique = set()
    if tags:
        with closing(open_read_only(path)) as db:
            for tag, payload in db.execute("""
                SELECT tag,payload FROM club_snapshots WHERE (tag,observed) IN
                (SELECT tag,max(observed) FROM club_snapshots GROUP BY tag)
            """):
                if tag in tags:
                    unique.update(m["tag"] for m in json.loads(payload)["members"])
    return len(tags), len(unique), len(unique & individual_tags(path))


def observations(path, tag):
    if not path.is_file():
        return []
    with closing(open_read_only(path)) as db:
        if "club_snapshots" not in tables(db):
            return []
        return [(json.loads(payload), datetime.fromisoformat(stamp)) for stamp, payload in db.execute(
            "SELECT observed,payload FROM club_snapshots WHERE tag=? ORDER BY observed", (tag,)
        )]


def roster(club):
    return {m["tag"]: m for m in club["members"] if not withdrawn(m["tag"])}


def membership(points, *, limit=30):
    seen, events, pending = {}, [], {}
    previous = None
    for club, stamp in points:
        current = roster(club)
        for tag, member in current.items():
            first = seen.get(tag, (stamp,))[0]
            seen[tag] = (first, stamp)
            if previous is None:
                continue
            old = previous.get(tag) or pending.get(tag)
            if not old:
                events.append((stamp, member, "Arrivée"))
            elif old["role"] != member["role"]:
                events.append((stamp, member, "Changement de rôle"))
        # Une absence isolée peut venir d’une réponse tronquée.
        for tag, old in pending.items():
            if tag not in current:
                events.append((stamp, old, "Départ confirmé"))
        pending = {t: m for t, m in (previous or {}).items() if t not in current}
        previous = current
    return seen, events[::-1][:limit]


def player_data(path, members, start, end, *, profiles=True):
    grouped = {label: defaultdict(Counter) for label in ("Brawlers", "Modes", "Cartes")}
    total = Counter()
    if path.is_file() and members:
        with closing(open_read_only(path)) as db:
            names = tables(db)
            marks = ",".join("?" for _ in members)
            if profiles and "ranked_profile_points" in names:
                for tag, rank, elo in db.execute(f"""
                    SELECT player_tag,rank_name,elo FROM ranked_profile_points
                    WHERE (player_tag,recorded_at) IN (
                        SELECT player_tag,max(recorded_at) FROM ranked_profile_points
                        WHERE player_tag IN ({marks}) GROUP BY player_tag)
                """, tuple(members)):
                    members[tag].update(rank=rank, elo=elo)
            if profiles and "brawler_trophy_points" in names and any(
                row[1] == "prestige" for row in db.execute("PRAGMA table_info(brawler_trophy_points)")
            ):
                for tag, prestige in db.execute(f"""
                    SELECT player_tag,sum(prestige) FROM brawler_trophy_points WHERE id IN (
                        SELECT max(id) FROM brawler_trophy_points WHERE player_tag IN ({marks})
                        GROUP BY player_tag,brawler_id) GROUP BY player_tag HAVING count(*)=count(prestige)
                """, tuple(members)):
                    members[tag]["prestige"] = prestige
            if "battles" in names:
                for tag, raw in db.execute(f"""
                    SELECT player_tag,payload FROM battles WHERE player_tag IN ({marks})
                    AND battle_time BETWEEN ? AND ?
                """, (*members, start.isoformat(timespec="microseconds"), end.isoformat(timespec="microseconds"))):
                    item = json.loads(raw)
                    battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
                    members[tag]["games"] += 1
                    if battle.get("type") not in RANKED_BATTLE_TYPES:
                        continue
                    outcome = battle_outcome(battle)
                    members[tag]["results"][outcome] += 1
                    total[outcome] += 1
                    for name in {name or ident for ident, name in brawler_picks(battle, tag)}:
                        grouped["Brawlers"][name][outcome] += 1
                    mode = present_mode(battle_mode(battle, event))
                    grouped["Modes"][mode][outcome] += 1
                    if name := text_or(event.get("map"), ""):
                        grouped["Cartes"][f"{mode} · {name}"][outcome] += 1
    breakdown = {}
    for label, groups in grouped.items():
        rows = [(name, BattleResults.from_counts(counts)) for name, counts in groups.items()]
        breakdown[label] = sorted(rows, key=lambda row: (-row[1].victories, -row[1].total, row[0]))
    return BattleResults.from_counts(total), breakdown


def report(path, club, points, days, now=None):
    now = now or utcnow()
    start = now - timedelta(days=days)
    seen, events = membership(points)
    tracked = individual_tags(path)
    members = {tag: dict(m, tracked=tag in tracked, games=0, results=Counter(), rank="", elo=None,
                         prestige=None, delta=None, dates=seen.get(tag)) for tag, m in roster(club).items()}
    changes = {}
    for duration in (1, 7, 30):
        cutoff = now - timedelta(days=duration)
        ref = next((c for c, t in reversed(points) if t <= cutoff), None)
        changes[duration] = points[-1][0]["trophies"] - ref["trophies"] if ref and points[-1][1] > cutoff else None
    window = [(dict(c, members=list(roster(c).values())), t) for c, t in points if start <= t <= now]
    if len(window) >= 2:
        first, last = roster(window[0][0]), roster(window[-1][0])
        for tag in first.keys() & last.keys() & members.keys():
            members[tag]["delta"] = last[tag]["trophies"] - first[tag]["trophies"]
    totals, groups = player_data(path, members, start, now)
    rows = list(members.values())
    for row in rows:
        results = BattleResults.from_counts(row.pop("results"))
        row.update(rate=results.winrate, decisive=results.decisive)
    measured = sorted((m for m in rows if m["delta"] is not None), key=lambda m: -m["delta"])
    history = AccountTrophyHistory(tuple(TrophyPoint(t, c["trophies"]) for c, t in window))
    return dict(members=rows, totals=totals, groups=groups, changes=changes, events=events,
                ranks=Counter(m["rank"] for m in rows if m["rank"]), tracked=sum(m["tracked"] for m in rows),
                active=sum(m["games"] > 0 for m in rows), games=sum(m["games"] for m in rows),
                leaders=[m for m in measured if m["delta"] > 0], down=sum(m["delta"] < 0 for m in measured),
                measured=len(measured), history=history, chart=present_trophy_chart(history.points),
                window=window, seen=seen)
