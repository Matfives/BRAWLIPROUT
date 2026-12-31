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
from app.daily import calendar_day
from app.ranked_history import day_rankings
from app.trophy_chart import present_trophy_chart
from app.trophy_history import TrophyPoint, select_account_trophy_period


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
    return {tag for tag in tags if not withdrawn(tag)}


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
                    unique.update(roster(json.loads(payload)))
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


def player_data(path, members, start, end, *, profiles=True, day=None):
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
                # La clé primaire permet de borner la lecture des JSON sur les grands clubs.
                field, prefix = ("battle_key", "time:") if day else ("battle_time", "")
                for tag, raw in db.execute(f"""
                    SELECT player_tag,payload FROM battles WHERE player_tag IN ({marks})
                    AND {field} BETWEEN ? AND ?
                """, (*members, prefix + start.isoformat(timespec="microseconds"),
                      prefix + end.isoformat(timespec="microseconds"))):
                    item = json.loads(raw)
                    battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
                    members[tag]["games"] += 1
                    if battle.get("type") not in RANKED_BATTLE_TYPES:
                        continue
                    outcome = battle_outcome(battle, event)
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


def daily_leaders(path, members, day):
    tracked = {tag: m for tag, m in members.items() if m["tracked"]}
    if not tracked or not path.is_file():
        return {}
    with closing(open_read_only(path)) as db:
        db.execute("BEGIN")
        names = tables(db)
        ranks = day_rankings(db, tracked, day) if "ranked_profile_points" in names else {}
        for tag, history in ranks.items():
            row = tracked[tag]
            row["elo_delta"] = history.delta
            row["elo_span"] = (history.points[0].recorded_at, history.observed_at)
        # Relevés individuels même si la composition du club n’a été observée qu’une fois.
        if "account_trophy_points" in names:
            marks = ",".join("?" for _ in tracked)
            lo, hi = (t.isoformat(timespec="microseconds") for t in day.window)
            rows = db.execute(f"""
                SELECT player_tag, recorded_at, trophies FROM account_trophy_points
                WHERE player_tag IN ({marks}) AND recorded_at BETWEEN ? AND ?
                UNION ALL
                SELECT player_tag, recorded_at, trophies FROM account_trophy_points
                WHERE id IN (SELECT max(id) FROM account_trophy_points
                    WHERE player_tag IN ({marks}) AND recorded_at < ? GROUP BY player_tag)
                ORDER BY player_tag, recorded_at
            """, (*tracked, lo, hi, *tracked, lo))
            points = defaultdict(list)
            for tag, stamp, value in rows:
                points[tag].append(TrophyPoint(datetime.fromisoformat(stamp), value))
            for tag, samples in points.items():
                history = select_account_trophy_period(tuple(samples), cutoff=day.start)
                if history.variation.delta is not None:
                    tracked[tag].update(delta=history.variation.delta, source="Profil",
                                        span=(history.points[0].recorded_at, history.latest.recorded_at))
    return {key: sorted((m for m in tracked.values() if m.get(key) is not None),
                        key=lambda m: (-m[key], m["tag"])) for key in ("delta", "elo_delta")}


def report(path, club, points, days, now=None, *, day=None):
    now = now or utcnow()
    day = day or calendar_day(days, now=now)
    start, end = day.window if day else (now - timedelta(days=days), now)
    seen, events = membership(points)
    tracked = individual_tags(path)
    members = {tag: dict(m, tracked=tag in tracked, games=0, results=Counter(), rank="", elo=None,
                         prestige=None, delta=None, dates=seen.get(tag)) for tag, m in roster(club).items()}
    samples = tuple(TrophyPoint(t, c["trophies"]) for c, t in points)
    periods = {n: select_account_trophy_period(samples, days=n, now=now) for n in (1, 7, 30)}
    changes = {n: period.variation.delta for n, period in periods.items()}
    history = (select_account_trophy_period(tuple(p for p in samples if start <= p.recorded_at <= end),
                                            cutoff=start) if day else periods[days])
    window = [(dict(c, members=list(roster(c).values())), t) for c, t in points
              if history.points and history.points[0].recorded_at <= t <= end]
    if len(window) >= 2:
        first, last = roster(window[0][0]), roster(window[-1][0])
        for tag in first.keys() & last.keys() & members.keys():
            members[tag]["delta"] = last[tag]["trophies"] - first[tag]["trophies"]
            if day:
                members[tag].update(source="Club", span=(window[0][1], window[-1][1]))
    rush = daily_leaders(path, members, day) if day else {}
    totals, groups = player_data(path, members, start, end, day=day)
    rows = list(members.values())
    for row in rows:
        results = BattleResults.from_counts(row.pop("results"))
        row.update(rate=results.winrate, decisive=results.decisive)
    measured = sorted((m for m in rows if m["delta"] is not None), key=lambda m: -m["delta"])
    return dict(members=rows, rush=rush, totals=totals, groups=groups, changes=changes, events=events,
                ranks=Counter(m["rank"] for m in rows if m["rank"]), tracked=sum(m["tracked"] for m in rows),
                active=sum(m["games"] > 0 for m in rows), games=sum(m["games"] for m in rows),
                leaders=[m for m in measured if m["delta"] > 0], down=sum(m["delta"] < 0 for m in measured),
                measured=len(measured), history=history, chart=present_trophy_chart(history.points, day=day),
                window=window, seen=seen, periods=periods)
