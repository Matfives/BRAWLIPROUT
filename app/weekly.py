"""Bilans publics à la demande. Les bornes SQL sont UTC, les lundis locaux."""

import json
from collections import Counter
from contextlib import closing
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_stats import battle_outcome, brawler_choices, brawler_key, brawler_picks
from app.battle_types import SHOWDOWN_FORMATS, is_trophy_battle, trophy_battle_mode
from app.brawler_catalog import brawler_portrait_path
from app.club_stats import individual_tags, membership, player_data, roster, tables
from app.presentation import as_dict, integer_or_none, text_or
from app.ranked_stats import RankedFilters, summarize_entries
from app.sqlite_backup import open_read_only
from app.trophy_history import TrophyPoint, select_account_trophy_period

PARIS = ZoneInfo("Europe/Paris")
UTC = timezone.utc
WEEK = timedelta(days=7)
KINDS = {"trophees": "Trophées", "classe": "Classé", "club": "Club"}
PRESTIGE = "account_prestige_trophy_points_v2"
TROPHIES = "account_trophy_points"
RANKS = "ranked_profile_points"
CLUBS = "club_snapshots"


def monday(stamp):
    day = stamp.astimezone(PARIS).date()
    return day - timedelta(days=day.weekday())


def bounds(day):
    return tuple(datetime.combine(d, time.min, PARIS).astimezone(UTC) for d in (day, day + WEEK))


def period(day):
    return f"{day:%d/%m/%Y} – {day + timedelta(days=6):%d/%m/%Y}"


def week_options(db, names, tag, kind):
    sources = {
        "club": [(CLUBS, "observed")],
        "classe": [("battles", "battle_time"), (RANKS, "recorded_at"), (RANKS, "last_seen")],
        "trophees": [("battles", "battle_time"), (TROPHIES, "recorded_at"), (PRESTIGE, "recorded_at")],
    }[kind]
    weeks = set()
    for table, field in sources:
        if table not in names:
            continue
        key = "tag" if table == CLUBS else "player_tag"
        # Une heure UTC ne chevauche jamais deux semaines parisiennes.
        for (hour,) in db.execute(f"""SELECT DISTINCT substr({field},1,13) FROM {table}
                                    WHERE {key}=? AND {field} IS NOT NULL""", (tag,)):
            weeks.add(monday(datetime.fromisoformat(hour + ":00+00:00")))
    return weeks


def local(stamp):
    return stamp.astimezone(PARIS).strftime("%d/%m/%Y à %Hh%M")


def series(points, start, stop):
    valid = [(t, v) for t, v in points if v is not None]
    if not valid:
        return dict(first=None, last=None, delta=None, span="", lines=[])
    a, b = valid[0], valid[-1]
    span = local(a[0]) if a == b else f"{local(a[0])} → {local(b[0])}"
    low, high = min(v for _, v in valid), max(v for _, v in valid)
    lines = [[]]
    for stamp, value in points:
        if value is None:
            lines.append([])
            continue
        x = 10 + 980 * ((stamp - start) / (stop - start))
        y = 100 if high == low else 180 - 160 * (value - low) / (high - low)
        lines[-1].append([round(x, 1), round(y, 1)])
    return dict(first=a[1], last=b[1], delta=b[1]-a[1] if b[0] > a[0] else None,
                span=span, lines=[line for line in lines if line])


def trophy_series(points, start, stop):
    """Le lundi borne les matchs. La référence garde sa date, même avant le lundi."""
    history = select_account_trophy_period(tuple(TrophyPoint(t, v) for t, v in points), cutoff=start)
    samples = [(point.recorded_at, point.trophies) for point in history.points]
    result = series(samples, min(start, samples[0][0]) if samples else start, stop)
    result.update(delta=history.variation.delta, coverage=history.coverage)
    return result


def best(rows, minimum):
    # Les listes du rapport Classé sont déjà triées de façon déterministe.
    return max((r for r in rows if r.totals.decisive >= minimum),
               key=lambda r: (r.totals.winrate, r.totals.decisive), default=None)


def trophy_highlights(items, tag):
    selections = [brawler_picks(i["battle"], tag) for i in items]
    names, aliases = brawler_choices(selections)
    gains = Counter()
    longest = streak = 0
    for item, picks in zip(items, selections):
        battle = item["battle"]
        streak = streak + 1 if battle_outcome(battle) == "victory" else 0
        longest = max(streak, longest)
        keys = {brawler_key(i, n, aliases) for i, n in picks}
        change = integer_or_none(battle.get("trophyChange"))
        if len(keys) == 1 and change is not None:
            gains[keys.pop()] += change
    key = min(gains, key=lambda k: (-gains[k], names[k], k), default=None)
    gain = f"{names[key]} +{gains[key]}" if key and gains[key] > 0 else None
    return dict(gain=gain, streak=longest or None)


def player_week(db, names, tag, kind, start, stop, minimum):
    lo, hi = (t.isoformat(timespec="microseconds") for t in (start, stop))
    params = tag, lo, hi
    items, nickname = [], ""
    if "battles" in names:
        for (raw,) in db.execute("""SELECT payload FROM battles WHERE player_tag=?
                AND battle_time>=? AND battle_time<? ORDER BY battle_time DESC""", params):
            item = json.loads(raw)
            battle = as_dict(item.get("battle"))
            if not nickname:
                teams = battle.get("teams")
                for team in [battle.get("players"), *(teams if isinstance(teams, list) else [])]:
                    for p in team if isinstance(team, list) else []:
                        if as_dict(p).get("tag") == tag:
                            nickname = text_or(p.get("name"), "")
            if kind == "classe":
                if battle.get("type") in RANKED_BATTLE_TYPES:
                    items.append(item)
            elif is_trophy_battle(item):
                mode = trophy_battle_mode(battle, as_dict(item.get("event")))
                battle["mode"] = "showdown" if mode in SHOWDOWN_FORMATS else mode
                items.append(item)
    report = summarize_entries(items, tag, RankedFilters(), comparison_sort="games")
    pick = next(iter(report.comparison), None)
    portrait = brawler_portrait_path(int(pick.key)) if pick and pick.key.isdigit() else None
    result = dict(name=nickname, totals=report.totals, pick=pick, portrait=portrait,
                  champion=best(report.comparison, minimum), modes=report.mode_rows[:3],
                  mode=best(report.mode_rows, minimum), arena=best(report.map_rows, minimum),
                  partner=next(iter(report.teammates), None), ally=best(report.teammates, 5))
    points, ranks, seasons = [], [], set()
    if kind == "classe":
        if RANKS in names:
            # Deux observations compactées peuvent encadrer le lundi local.
            for first, last, rank, elo, season in db.execute("""
                    SELECT recorded_at,last_seen,rank_name,elo,season FROM ranked_profile_points
                    WHERE player_tag=? AND last_seen>=? AND recorded_at<? ORDER BY recorded_at""", params):
                for stamp in sorted({first, last}):
                    if lo <= stamp < hi:
                        if season is not None:
                            seasons.add(season)
                        if rank:
                            ranks.append(rank)
                        points.append((datetime.fromisoformat(stamp), elo))
        result.update(ranks=ranks, reset=len(seasons) > 1)
    else:
        def readings(table):
            if table not in names:
                return []
            samples = [(datetime.fromisoformat(t), v) for t, v in db.execute(f"""
                SELECT recorded_at,trophies FROM {table} WHERE player_tag=?
                AND recorded_at>=? AND recorded_at<? ORDER BY recorded_at""", params)]
            if any(v is not None for _, v in samples) and not any(t == start and v is not None for t, v in samples):
                previous = db.execute(f"""SELECT recorded_at,trophies FROM {table}
                    WHERE player_tag=? AND recorded_at<? AND trophies IS NOT NULL
                    ORDER BY recorded_at DESC,rowid DESC LIMIT 1""", (tag, lo)).fetchone()
                if previous:
                    samples.insert(0, (datetime.fromisoformat(previous[0]), previous[1]))
            return samples
        points = readings(TROPHIES)
        prestige = readings(PRESTIGE)
        result.update(prestige=trophy_series(prestige, start, stop), **trophy_highlights(items, tag))
        result["observed"] = bool(prestige)
    curve = (series if kind == "classe" else trophy_series)(points, start, stop)
    if result.get("reset"):
        curve.update(delta=None, lines=[])
    result.update(curve=curve, available=bool(items or points or result.get("observed")))
    return result


def club_week(db, names, path, tag, start, stop, minimum):
    if CLUBS not in names:
        return {}
    previous = db.execute("""SELECT observed,payload FROM club_snapshots WHERE tag=? AND observed<?
                             ORDER BY observed DESC LIMIT 2""", (tag, start.isoformat())).fetchall()
    rows = db.execute("""SELECT observed,payload FROM club_snapshots WHERE tag=? AND observed>=?
                         AND observed<? ORDER BY observed""", (tag, start.isoformat(), stop.isoformat()))
    points = [(json.loads(raw), datetime.fromisoformat(t)) for t, raw in rows]
    if not points:
        return {}
    prior = [(json.loads(raw), datetime.fromisoformat(t)) for t, raw in reversed(previous)]
    _, events = membership(prior + points, limit=None)
    changes = Counter(label for t, _, label in events if t >= start)
    if prior and points[0][1] > start:
        points.insert(0, prior[-1])
    club = points[-1][0]
    first, last = roster(points[0][0]), roster(club)
    members = {k: dict(games=0, results=Counter()) for k in last}
    totals, groups = player_data(path, members, start, stop - timedelta(microseconds=1), profiles=False)
    deltas = {k: last[k]["trophies"] - first[k]["trophies"] for k in first.keys() & last.keys()}
    leaders = sorted((k for k in deltas if deltas[k] > 0), key=lambda k: (-deltas[k], k))
    composition = (sum(last[k]["trophies"] for k in last.keys() - first.keys())
                   - sum(first[k]["trophies"] for k in first.keys() - last.keys()))
    badge = club.get("badgeId")
    return dict(available=True, name=club["name"], badge=badge, count=len(last),
                curve=trophy_series([(t, c["trophies"]) for c, t in points], start, stop),
                active=sum(m["games"] > 0 for m in members.values()),
                tracked=len(individual_tags(path) & last.keys()), totals=totals,
                joined=changes["Arrivée"], left=changes["Départ confirmé"],
                shared=sum(deltas.values()) if len(points) > 1 and deltas else None,
                composition=composition if len(points) > 1 else None,
                leaders=[(last[k]["name"], deltas[k]) for k in leaders[:3]],
                collective=[(n, r) for n, r in groups["Brawlers"] if r.decisive >= minimum][:3])


def recap(path, tag, kind, day, now, minimum=5):
    from app.config import withdrawn
    if kind != "club" and withdrawn(tag):
        return {}
    current = monday(now)
    start, stop = bounds(day)
    stop = min(stop, now.astimezone(UTC) + timedelta(microseconds=1))
    options = {day, current, current - WEEK}
    data = {}
    if path.is_file():
        with closing(open_read_only(path)) as db:
            names = tables(db)
            options.update(week_options(db, names, tag, kind))
            if kind == "club":
                data = club_week(db, names, path, tag, start, stop, minimum)
            else:
                data = player_week(db, names, tag, kind, start, stop, minimum)
    data.update(weeks=[(d, period(d)) for d in sorted(options, reverse=True) if d <= current],
                current=current, day=day, period=period(day), minimum=minimum)
    return data
