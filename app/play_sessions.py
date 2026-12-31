"""Analyse à la demande du journal privé. Aucune écriture ni dépendance HTTP."""
import json
from time import monotonic
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import accumulate
from statistics import median

from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_participants import player_teammates
from app.battle_stats import BattleResults, battle_outcome, brawler_picks
from app.battle_time import parse_battle_time
from app.battle_types import is_trophy_battle, trophy_battle_mode
from app.brawler_catalog import brawler_display_name
from app.club_stats import tables
from app.config import normalize_tag, withdrawn
from app.presentation import as_dict, integer_or_none, present_mode, text_or
from app.sqlite_backup import open_read_only

GAP = timedelta(minutes=30)
WINDOW = timedelta(minutes=15)
KINDS = {"trophy": "Trophées", "rank": "Classé", "mixed": "Mixte", "other": "Autres"}
OUTCOMES = {"victory": "Victoire", "defeat": "Défaite", "draw": "Égalité", "unknown": "Inconnu"}
PAGE = 10
KEY = "%Y%m%dT%H%M%S%fZ"


@dataclass(slots=True)
class Match:
    time: datetime
    kind: str
    outcome: str
    change: int | None
    brawlers: tuple = ()
    mode: str = ""
    arena: str = ""
    team: tuple = ()


def match_at(time, raw, tag, details):
    try:
        item = as_dict(json.loads(raw))
    except (ValueError, TypeError):
        item = {}
    battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
    kind = "rank" if battle.get("type") in RANKED_BATTLE_TYPES else (
        "trophy" if is_trophy_battle(item) else "other")
    delta = integer_or_none(battle.get("trophyChange")) if kind == "trophy" else None
    match = Match(time, kind, battle_outcome(battle, event), delta)
    if details:
        match.brawlers = tuple(dict.fromkeys(
            brawler_display_name(int(key) if key else None, name or "Brawler " + key)
            for key, name in brawler_picks(battle, tag)))
        match.mode = present_mode(trophy_battle_mode(battle, event))
        match.arena = text_or(event.get("map"), "Carte inconnue")
        match.team = tuple(player_teammates(battle, tag).items())
    return match


def segment(matches, gap=GAP):
    """Entrées triées dans un seul sens. Une pause exacte de 30 min sépare deux sessions."""
    group = []
    for match in matches:
        if group and abs(match.time - group[-1].time) >= gap:
            yield group
            group = []
        group.append(match)
    if group:
        yield group


def _elo_samples(db, tag, now, schema, groups=()):
    if "ranked_profile_points" not in schema:
        return [], []
    samples = []
    sql = "SELECT recorded_at,last_seen,elo,season FROM ranked_profile_points WHERE player_tag=?"
    params = [tag]
    if groups:
        # L'archive compacte les relevés identiques. Garder les deux bornes si
        # leur intervalle chevauche une fenêtre, même si la première est ancienne.
        windows = []
        for group in groups:
            windows.append("(last_seen >= ? AND recorded_at <= ?)")
            params.extend([(group[0].time - WINDOW).isoformat(timespec="microseconds"),
                           (group[-1].time + WINDOW).isoformat(timespec="microseconds")])
        sql += " AND (" + " OR ".join(windows) + ")"
    for first, last, elo, season in db.execute(sql, params):
        for stamp in {first, last}:
            t = parse_battle_time(stamp)
            if t and t <= now:
                samples.append((t, elo, season))
    samples.sort(key=lambda row: row[0])
    return [s[0] for s in samples], samples


def elo_span(group, observations):
    # Encadrement strict, sans interpolation ni attribution à une partie individuelle.
    if not any(m.kind == "rank" for m in group):
        return None
    times, samples = observations
    start, end = group[0].time, group[-1].time
    a, b = bisect_left(times, start) - 1, bisect_right(times, end)
    if a < 0 or b >= len(times) or start - times[a] > WINDOW or times[b] - end > WINDOW:
        return None
    season = samples[a][2]
    if season is None or any(s != season or type(v) is not int for _, v, s in samples[a:b+1]):
        return None
    return dict(delta=samples[b][1] - samples[a][1], before=samples[a], after=samples[b])


def score(matches):
    return BattleResults.from_counts(Counter(m.outcome for m in matches))


def _summary(group, observations):
    kinds = {m.kind for m in group}
    changes = [m.change for m in group if m.kind == "trophy"]
    start, end = group[0].time, group[-1].time
    return dict(key=start.strftime(KEY), start=start, end=end,
                minutes=int((end - start).total_seconds() // 60),
                kind=next(iter(kinds)) if len(kinds) == 1 else "mixed",
                results=score(group), elo=elo_span(group, observations),
                trophies=sum(changes) if changes and None not in changes else None,
                known=len(changes) - changes.count(None), expected=len(changes))


def _rows(groups):
    return sorted(((label, score(matches)) for label, matches in groups.items()),
                  key=lambda row: (-row[1].total, row[0]))


def breakdown(group):
    categories = {name: defaultdict(list) for name in ("Brawlers", "Modes", "Cartes", "Coéquipiers")}
    streak = Counter()
    best = Counter()
    balance = 0
    line = []
    bins = [[], [], []]
    teammates = {}
    for m in group:
        for name in m.brawlers:
            categories["Brawlers"][name].append(m)
        categories["Modes"][m.mode].append(m)
        categories["Cartes"][m.arena].append(m)
        for tag, name in m.team:
            teammates[tag] = name
            categories["Coéquipiers"][tag].append(m)
        for result in ("victory", "defeat"):
            streak[result] = streak[result] + 1 if m.outcome == result else 0
            best[result] = max(best[result], streak[result])
        balance += (m.outcome == "victory") - (m.outcome == "defeat")
        line.append(balance)
        elapsed = (m.time - group[0].time).total_seconds()
        bins[min(2, int(elapsed // 900))].append(m)
    tables_out = {name: _rows(rows) for name, rows in categories.items()}
    tables_out["Coéquipiers"] = [(f"{teammates[tag]} · {tag}", r)
                                  for tag, r in tables_out["Coéquipiers"] if not withdrawn(tag)]
    leaders = {}
    for name in ("Brawlers", "Modes"):
        candidates = [(label, r) for label, r in tables_out[name]
                      if r.decisive >= 5 and label != "Mode non renseigné"]
        if candidates:
            leaders[name] = max(candidates, key=lambda row: (row[1].winrate, row[1].decisive))
    half = len(group) // 2
    halves = [score(group[:half]), score(group[-half:])] if half else []
    changes = [m.change for m in group if m.kind == "trophy"]
    trophy_line = list(accumulate(changes)) if None not in changes else []
    return dict(trophy_line=trophy_line, matches=group, line=line, streak=best, tables=tables_out, leaders=leaders,
                halves=halves if halves and min(r.decisive for r in halves) >= 3 else [],
                intervals=list(zip(("0 à < 15 min", "15 à < 30 min", "30 min et +"), map(score, bins))))


def pooled(sessions):
    counts = Counter()
    for s in sessions:
        r = s["results"]
        counts.update(victory=r.victories, defeat=r.defeats, draw=r.draws, unknown=r.unknown)
    return BattleResults.from_counts(counts)


def trends(sessions):
    rates = [s["results"].winrate for s in sessions if s["results"].decisive >= 5]
    periods = [pooled(sessions[:5]), pooled(sessions[5:10])]
    return dict(total=pooled(sessions), count=len(sessions), sample=len(rates),
                spread=round(max(rates) - min(rates), 1) if len(rates) >= 3 else None,
                typical=median(rates) if len(rates) >= 3 else None,
                periods=periods if len(sessions) >= 10 and min(r.decisive for r in periods) >= 10 else [])


def _matches(db, tag, now, details=False, start=None):
    order = "ASC" if details else "DESC"
    lower = (start - GAP).isoformat(timespec="microseconds") if start else ""
    # Depuis la création de l'archive, time:<UTC à six décimales> est la clé des
    # parties datées. La clé primaire permet de lire dans les deux sens sans tri des JSON.
    rows = db.execute(f"""SELECT battle_time, payload FROM battles
                          WHERE player_tag=? AND battle_key BETWEEN ? AND ?
                          ORDER BY battle_key {order}""",
                      (tag, "time:" + lower, "time:" + now.isoformat(timespec="microseconds")))
    for stamp, raw in rows:
        t = parse_battle_time(stamp)
        if t and t <= now:
            yield match_at(t, raw, tag, details)


def _detail_group(db, tag, now, key):
    start = parse_battle_time(key)
    if not start or start.year < 2017 or start > now or start.strftime(KEY) != key:
        raise LookupError
    for group in segment(_matches(db, tag, now, True, start)):
        if group[0].time == start:
            return group
        if group[-1].time >= start:
            break
    raise LookupError


def report(path, tag, *, days=30, day=None, kind="", page=1, keys=(), now=None, deadline=None):
    """Le serveur appelant doit autoriser le tag. Même instantané pour les comparaisons."""
    tag = normalize_tag(tag)
    if withdrawn(tag) or len(keys) > 2 or len(set(keys)) != len(keys):
        raise LookupError
    now = now or datetime.now(timezone.utc)
    cutoff = day.start if day else now - timedelta(days=days) if days else None
    sessions = []
    missing = 0
    if path.exists():
        with closing(open_read_only(path)) as db:
            if deadline is not None:
                # SQLite reprend la main entre les lignes décodées par Python.
                # Une interruption annule le rapport entier, sans statistiques tronquées.
                db.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
            db.execute("BEGIN")
            schema = tables(db)
            if "battles" in schema:
                if keys:
                    groups = [_detail_group(db, tag, now, k) for k in keys]
                    observations = _elo_samples(db, tag, now, schema, groups)
                    return dict(details=[{**_summary(g, observations), **breakdown(g)} for g in groups])
                observations = _elo_samples(db, tag, now, schema)
                missing = db.execute("SELECT COUNT(*) FROM battles WHERE player_tag=? AND battle_time IS NULL",
                                     (tag,)).fetchone()[0]
                for group in segment(_matches(db, tag, now)):
                    # Période appliquée à la fin, jamais au milieu d'une session.
                    if cutoff and group[0].time < cutoff:
                        break
                    if day and group[0].time > day.end:
                        continue
                    session = _summary(group[::-1], observations)
                    if not kind or session["kind"] == kind:
                        sessions.append(session)
    if keys:
        raise LookupError
    pages = max(1, (len(sessions) + PAGE - 1) // PAGE)
    page = max(1, min(pages, page))
    return dict(sessions=sessions[(page-1)*PAGE:page*PAGE], page=page, pages=pages,
                trends=trends(sessions), missing=missing)
