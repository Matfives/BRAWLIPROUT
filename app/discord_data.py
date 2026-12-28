"""Projections du site vers les onze schémas publics Discord."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from itertools import groupby

from app import weekly
from app.account_prestige_trophies import prestige_trophy_total
from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_stats import battle_outcome, brawler_picks
from app.battle_types import SHOWDOWN_FORMATS, is_trophy_battle, trophy_battle_mode
from app.brawler_catalog import brawler_display_name
from app.club_stats import roster, tables
from app.config import withdrawn
from app.presentation import as_dict, battle_mode, integer_or_none, present_mode
from app.ranked_stats import RankedFilters, summarize_entries
from app.showdown_placements import showdown_rank
from app.trophy_history import (
    TrophyPoint,
    _brawler_period,
    select_account_trophy_period,
)
from app.weekly_pages import threshold


def label(value):
    if not isinstance(value, str) or "@" in value:
        return None
    return " ".join(value.split())[:128] or None


def public(tag, name, at=None):
    return {"tag": tag, "visibility": "public", "name": label(name), "observed_at": at}


def check_visibility(data, command):
    subjects = data.get("players", [data]) if command not in {"club", "classement"} else []
    for field in ("allies", "leaders", "members"):
        if isinstance(data.get(field), list):
            subjects.extend(data[field])
    if any(withdrawn(row["tag"]) for row in subjects):
        raise LookupError


def result(r):
    return {"wins": r.victories, "losses": r.defeats, "draws": r.draws, "unknown": r.unknown}


def summary(items, tag, *, trophy_modes=True):
    return summarize_entries(items, tag, RankedFilters(), comparison_sort="games", trophy_modes=trophy_modes)


def highlights(report):
    def locations(rows, maps=False):
        best = sorted(
            (r for r in rows if r.totals.decisive >= 10),
            key=lambda r: (-r.totals.winrate, -r.totals.decisive),
        )
        selected = dict.fromkeys(rows[:5] + best[:5])
        return [
            {
                "name": label(f"{present_mode(r.mode)} · {r.name}" if maps else r.name) or "—",
                "results": result(r.totals),
            }
            for r in selected
        ]

    return {
        "fighters": [
            {"name": label(r.name) or "—", "results": result(r.totals)} for r in report.comparison[:200]
        ],
        "modes": locations(report.mode_rows),
        "maps": locations(report.map_rows, True),
    }


def battle_row(at, item, tag):
    battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
    names = [
        brawler_display_name(int(key) if key else None, name) for key, name in brawler_picks(battle, tag)
    ]
    mode = battle_mode(battle, event)
    showdown = SHOWDOWN_FORMATS.get(trophy_battle_mode(battle, event))
    return {
        "at": at,
        "mode": label(present_mode(mode)) if mode else None,
        "map": label(event.get("map")),
        "brawler": label(" / ".join(names)),
        "outcome": battle_outcome(battle, event),
        "placement": showdown_rank(battle, showdown) if showdown else integer_or_none(battle.get("rank")),
        "delta": integer_or_none(battle.get("trophyChange")),
    }


def bounded(rows, maximum=15000):
    for i, row in enumerate(rows):
        if i >= maximum:
            raise ValueError("Lecture trop importante")
        yield row


def checked_matches(db, tag, cutoff="", stop="9999"):
    # La projection statistique du site matérialise les entrées en mémoire.
    # Refuser une archive trop lourde avant sa désérialisation.
    where = "player_tag=?"
    args = [tag]
    if cutoff:
        where += " AND battle_time>=? AND battle_time<?"
        args.extend([cutoff, stop])
    count, size = db.execute(
        f"""SELECT count(*),sum(length(cast(payload AS blob))) FROM
        (SELECT payload FROM battles WHERE {where} LIMIT 15001)""",
        args,
    ).fetchone()
    if count > 15000 or (size or 0) > 24 * 1024 * 1024:
        raise ValueError("Budget d'archive dépassé")


def compact(points):
    if len(points) <= 3000:
        return points
    keep = {0, len(points) - 1}
    step = (len(points) + 999) // 1000
    for start in range(0, len(points), step):
        indices = range(start, min(start + step, len(points)))
        for choose in (min, max):
            keep.add(choose(indices, key=lambda i: points[i]["value"]))
    for i, p in enumerate(points):
        if i and p.get("break_before"):
            keep.update((i - 1, i))
    if len(keep) > 4000:
        raise ValueError
    return [points[i] for i in sorted(keep)]


def trend(db, names, tag, cutoff="", stop="9999", baseline=False):
    out = {}
    for key, table in (("trophies", weekly.TROPHIES), ("prestige", weekly.PRESTIGE), ("elo", weekly.RANKS)):
        if table not in names or baseline and key != "trophies":
            continue
        if key == "elo":
            rows = db.execute(
                """SELECT recorded_at, elo, season, last_seen FROM ranked_profile_points
                WHERE player_tag=? AND last_seen>=? AND recorded_at<? ORDER BY recorded_at""",
                (tag, cutoff, stop),
            )
        else:
            rows = db.execute(
                f"""SELECT recorded_at,trophies,NULL,recorded_at FROM {table}
                WHERE player_tag=? AND recorded_at>=? AND recorded_at<? ORDER BY recorded_at,rowid""",
                (tag, cutoff, stop),
            )
        points = {}
        previous, gap = None, False
        for at, value, season, last in bounded(rows, 100000):
            if value is None:
                gap = True
                continue
            at = last if at < cutoff else at
            point = {"at": at, "value": value}
            if gap or (season is not None and previous is not None and season != previous):
                point["break_before"] = True
            points[at] = point
            gap = False
            if season is not None:
                previous = season
        series = list(points.values())
        if baseline and series and series[0]["at"] > cutoff:
            row = db.execute(
                """SELECT recorded_at,trophies FROM account_trophy_points WHERE player_tag=?
                AND recorded_at<? ORDER BY recorded_at DESC,rowid DESC LIMIT 1""",
                (tag, cutoff),
            ).fetchone()
            if row:
                series.insert(0, {"at": row[0], "value": row[1]})
        out[key] = compact(series)
    return out


def club_data(db, names, tag, command):
    if weekly.CLUBS not in names:
        raise LookupError
    points = []
    for at, raw in bounded(
        db.execute("SELECT observed,payload FROM club_snapshots WHERE tag=? ORDER BY observed", (tag,))
    ):
        club = json.loads(raw)
        visible = roster(club)
        # Le total officiel inclut même les personnes retirées. Masquer les agrégats concernés.
        points.append(
            TrophyPoint(
                datetime.fromisoformat(at), club["trophies"] if len(visible) == len(club["members"]) else None
            )
        )
    if not points or club["tag"] != tag:
        raise LookupError
    base = public(tag, club["name"], at)
    members = [dict(public(t, m["name"], at), trophies=m["trophies"]) for t, m in visible.items()]
    if command == "classement":
        return dict(base, members=members)
    now = points[-1].recorded_at
    active = None
    if "battles" in names:
        active = sum(
            db.execute(
                """SELECT 1 FROM battles WHERE player_tag=? AND battle_time BETWEEN ? AND ?
                                LIMIT 1""",
                (t, iso(now - weekly.WEEK), iso(now)),
            ).fetchone()
            is not None
            for t in visible
        )
    delta = select_account_trophy_period(tuple(points), days=7, now=now).variation.delta
    return dict(
        base,
        members=len(members),
        trophies=points[-1].trophies,
        required=club.get("requiredTrophies"),
        active=active,
        delta_7d=delta if all(p.trophies is not None for p in points) else None,
        leaders=sorted(members, key=lambda m: (-m["trophies"], m["tag"]))[:3],
    )


def iso(dt):
    return dt.astimezone(UTC).isoformat(timespec="microseconds")


def identity(db, names, collector, tag):
    cached = collector.latest(tag)
    profile = cached.profile if cached and cached.profile else {}
    if profile and profile.get("tag") != tag:
        raise LookupError
    times = [iso(cached.fetched_at)] if cached and cached.fetched_at else []
    latest = {}
    for table, field in [
        (weekly.TROPHIES, "recorded_at"),
        (weekly.PRESTIGE, "recorded_at"),
        (weekly.RANKS, "last_seen"),
        ("battles", "battle_time"),
    ]:
        if table in names:
            columns = {weekly.RANKS: "rank_name,elo", "battles": "1"}.get(table, "trophies")
            row = db.execute(
                f"SELECT {field},{columns} FROM {table} WHERE player_tag=? ORDER BY {field} DESC LIMIT 1",
                (tag,),
            ).fetchone()
            if row:
                latest[table] = row
                if row[0]:
                    times.append(row[0])
    if not profile and not latest:
        raise LookupError
    at = max(times, default=None)
    rank = latest.get(weekly.RANKS, (None, None, None))
    base = public(tag, profile.get("name"), at)
    info = dict(
        base,
        trophies=profile.get("trophies", latest.get(weekly.TROPHIES, (None, None))[1]),
        record=profile.get("highestTrophies"),
        level=profile.get("expLevel"),
        club=label(as_dict(profile.get("club")).get("name")),
        prestige=latest[weekly.PRESTIGE][1] if weekly.PRESTIGE in latest else prestige_trophy_total(profile),
        unlocked=len(profile["brawlers"]) if isinstance(profile.get("brawlers"), list) else None,
        victories_3v3=profile.get("3vs3Victories"),
        solo_wins=profile.get("soloVictories"),
        duo_wins=profile.get("duoVictories"),
        rank=label(rank[1]),
        elo=rank[2],
    )
    return base, info, rank


def fighters(db, names, tag, report):
    by_key = {r.key: {"name": label(r.name) or "—", "results": result(r.totals)} for r in report.comparison}
    if "brawler_trophy_points" in names:
        cursor = db.cursor()
        cursor.row_factory = sqlite3.Row
        rows = cursor.execute(
            """SELECT * FROM brawler_trophy_points WHERE player_tag=?
                                 ORDER BY brawler_id, recorded_at,id""",
            (tag,),
        )
        for key, group in groupby(bounded(rows, 100000), key=lambda r: r["brawler_id"]):
            points = list(group)
            last = points[-1]
            progress, _, _ = _brawler_period(points, None)
            name = brawler_display_name(key, last["brawler_name"] or str(key))
            by_key.setdefault(str(key), {"name": label(name) or "—"}).update(
                trophies=last["trophies"], delta=progress.delta
            )
    return list(by_key.values())[:200]


def read(db, collector, command, tags, params):
    names, tag = tables(db), tags[0]
    if command in {"club", "classement"}:
        return club_data(db, names, tag, command)
    if command == "comparer":
        return {"players": [identity(db, names, collector, t)[1] for t in tags]}
    base, info, rank = identity(db, names, collector, tag)
    if command == "profil":
        return info
    stamp = base["observed_at"]
    end = datetime.fromisoformat(stamp) if stamp else datetime.now(UTC)
    query = "SELECT battle_time,payload FROM battles WHERE player_tag=?"
    order = " ORDER BY battle_time DESC,battle_key DESC"
    if command == "historique":
        page = int(params["page"])
        total = (
            db.execute("SELECT count(*) FROM battles WHERE player_tag=?", (tag,)).fetchone()[0]
            if "battles" in names
            else 0
        )
        if (page - 1) * 5 >= max(total, 1):
            raise LookupError
        rows = db.execute(query + order + " LIMIT 5 OFFSET ?", (tag, (page - 1) * 5)) if total else []
        return dict(
            base, page=page, total=total, battles=[battle_row(t, json.loads(raw), tag) for t, raw in rows]
        )
    if command == "recap":
        day = weekly.monday(datetime.now(UTC)) - weekly.WEEK
        start, stop = weekly.bounds(day)
        if "battles" in names:
            checked_matches(db, tag, iso(start), iso(stop))
        week = weekly.player_week(db, names, tag, "trophees", start, stop, threshold())
        return dict(
            base,
            monday=day.isoformat(),
            results=result(week["totals"]) if week["available"] else None,
            trophy_delta=week["curve"]["delta"],
            streak=week["streak"],
            favorite=label(week["pick"].name) if week["pick"] else None,
            trend=trend(db, names, tag, iso(start), iso(stop), baseline=True),
        )
    period = params.get("period", "7" if command == "stats" else "all")
    cutoff = iso(end - timedelta(days=int(period))) if period != "all" else ""
    if cutoff:
        query += " AND battle_time>=?"
    if "battles" in names:
        checked_matches(db, tag, cutoff)
    rows = db.execute(query + order, (tag, cutoff) if cutoff else (tag,)) if "battles" in names else []
    if command == "profil-complet":
        # Même instantané borné pour les courbes et les parties. Libérer SQLite
        # avant le décodage JSON et les agrégations CPU, sans nouvelle lecture.
        curves = trend(db, names, tag, cutoff)
        rows = list(bounded(rows))
        db.rollback()
    items, dates, trophies, recent = [], [], [], []
    for at, raw in bounded(rows):
        item = json.loads(raw)
        battle = as_dict(item.get("battle"))
        if command == "ranked" and battle.get("type") not in RANKED_BATTLE_TYPES:
            continue
        if is_trophy_battle(item):
            trophies.append(item)
        if command == "profil-complet" and len(recent) < 5:
            recent.append(battle_row(at, item, tag))
        items.append(item)
        if at:
            dates.append(at)
    report = summary(items, tag, trophy_modes=command != "ranked")
    totals = result(report.totals) if items else None
    first = dates[-1] if dates else None
    if command == "stats":
        tr = summary(trophies, tag)
        modes = sorted(
            (m for m in tr.mode_rows if m.totals.decisive >= threshold()),
            key=lambda m: (-m.totals.winrate, -m.totals.decisive),
        )
        return dict(
            base,
            first=first,
            last=dates[0] if dates else None,
            results=totals,
            picks=[{"name": label(r.name) or "—", "games": r.totals.total} for r in tr.comparison[:3]],
            modes=[{"name": label(m.name) or "—", "results": result(m.totals)} for m in modes[:3]],
        )
    if command == "ranked":
        base["observed_at"] = rank[0]
        data = dict(base, first=first, rank=info["rank"], elo=rank[2], results=totals, top=highlights(report))
        if rank[0] and rank[2] is not None:
            start = iso(datetime.fromisoformat(rank[0]) - weekly.WEEK)
            points = list(
                bounded(
                    db.execute(
                        """SELECT recorded_at,elo,season,last_seen FROM ranked_profile_points
                WHERE player_tag=? AND last_seen>=? ORDER BY recorded_at""",
                        (tag, start),
                    )
                )
            )
            if points and len({r[2] for r in points}) == 1 and points[0][2] is not None:
                original = next(
                    ((seen if t < start else t, v) for t, v, _, seen in points if v is not None), None
                )
                if original and original[0] < rank[0]:
                    data.update(since=original[0], elo_delta=rank[2] - original[1])
        return data
    if command == "brawlers":
        return dict(base, first=first, fighters=fighters(db, names, tag, report))
    if command != "profil-complet":
        curves = trend(db, names, tag, cutoff)
    first = min([s[0]["at"] for s in curves.values() if s] + ([first] if first else []), default=None)
    if command == "progression":
        changes = [integer_or_none(item["battle"].get("trophyChange")) for item in trophies]
        known = [v for v in changes if v is not None]
        return dict(
            base,
            first=first,
            period=period,
            trend=curves,
            results=totals,
            gains=sum(max(0, v) for v in known) if known else None,
            losses=sum(max(0, -v) for v in known) if known else None,
        )
    allies = [
        dict(public(m.tag, m.name), results=result(m.totals))
        for m in report.teammates
        if m.totals.total >= 5 and not withdrawn(m.tag)
    ]
    return dict(
        info,
        first=first,
        results=totals,
        trend=curves,
        top=highlights(report),
        allies=allies[:5],
        recent=recent,
    )
