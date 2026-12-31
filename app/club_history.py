"""Lecture locale des séries. Les ruptures séparent les périodes observées."""
from contextlib import closing
from datetime import datetime, timedelta, timezone

from app.brawl_api import BrawlAPIError
from app.club_rankings import ZONES, interval
from app.club_stats import roster
from app.clubs import utcnow, validate_club
from app.presentation import PARIS
from app.sqlite_backup import open_read_only


def curve(samples, gap, inverted=False):
    valid = [v for _, v in samples if v is not None]
    if not valid:
        return None
    low, high = min(valid), max(valid)
    start, end = samples[0][0], samples[-1][0]
    span = max(1, (end - start).total_seconds())
    path, previous = [], None
    for stamp, value in samples:
        if value is None:
            previous = None
            continue
        x = 36 + 270 * (stamp - start).total_seconds() / span
        fraction = (value - low) / (high - low) if high > low else .5
        y = 12 + 90 * (fraction if inverted else 1 - fraction)
        command = "L" if previous and stamp - previous <= gap else "M"
        path.append(f"{command}{x:.1f},{y:.1f}h0")
        previous = stamp
    return dict(path="".join(path), start=start, end=end, count=len(valid),
                top=low if inverted else high, bottom=high if inverted else low)


def standings(rows, now, days, gap):
    result = dict(state="missing", record=None, stamp=None, today=None, week=None,
                  chart=None, passages=[], rank=None)
    if not rows:
        return result
    midnight = now.astimezone(PARIS).replace(hour=0, minute=0, second=0, microsecond=0)
    week = now - timedelta(days=7)
    samples, passages = [], []
    start = now - timedelta(days=days)
    previous = baseline = weekly = None
    for epoch, state, rank in rows:
        stamp = datetime.fromtimestamp(epoch, timezone.utc)
        if rank and (not result["record"] or rank < result["record"][0]):
            result["record"] = rank, stamp
        if stamp >= midnight and baseline is None:
            baseline = rank
        if week - gap <= stamp <= week:
            weekly = rank
        if stamp >= start:
            samples.append((stamp, rank))
            if previous and stamp - previous[0] <= gap and state == previous[1] == "ok":
                before, after = previous[2] or 201, rank or 201
                levels = [n for n in (10, 50, 100, 200) if min(before, after) <= n < max(before, after)]
                if levels:
                    passages.append((stamp, "Entrée" if after < before else "Sortie", levels))
        previous = stamp, state, rank
    result.update(stamp=stamp, passages=passages[::-1], chart=curve(samples, gap, True))
    if state == "ok" and -timedelta(seconds=2) <= now - stamp <= gap:
        result.update(state="ranked" if rank else "absent", rank=rank)
        if rank and baseline and stamp >= midnight and any(t >= midnight and r for t, r in samples[:-1]):
            result["today"] = baseline - rank
        if rank and weekly:
            result["week"] = weekly - rank
    elif state == "error":
        result["state"] = "error"
    return result


def rankings(path, tag, days, now):
    data = {zone: [] for zone in ZONES}
    records = {}
    gap = timedelta(seconds=interval() * 1.5)
    cutoff = (now - timedelta(days=max(days, 7)) - gap).timestamp()
    if path.is_file():
        with closing(open_read_only(path)) as db:
            db.execute("BEGIN")
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='club_rank_runs'").fetchone():
                for zone in ZONES:
                    records[zone] = db.execute("""
                        SELECT rank, stamp FROM club_rank_points
                        WHERE tag=? AND zone=? ORDER BY rank, stamp LIMIT 1
                    """, (tag, zone)).fetchone()
                    data[zone] = db.execute("""
                        SELECT r.stamp,r.state,p.rank FROM club_rank_runs r
                        LEFT JOIN club_rank_points p ON p.tag=? AND p.zone=r.zone AND p.stamp=r.stamp
                        WHERE r.zone=? AND r.stamp>=? ORDER BY r.stamp
                    """, (tag, zone, cutoff)).fetchall()
                    if not data[zone]:
                        data[zone] = db.execute("""
                            SELECT stamp,state,NULL FROM club_rank_runs
                            WHERE zone=? ORDER BY stamp DESC LIMIT 1
                        """, (zone,)).fetchall()
    boards = {ZONES[z]: standings(rows, now, days, gap) for z, rows in data.items()}
    for zone, record in records.items():
        if record:
            boards[ZONES[zone]]["record"] = record[0], datetime.fromtimestamp(record[1], timezone.utc)
    return boards


def movements(points, tag, minutes, start):
    gap = timedelta(minutes=minutes * 1.5)
    events, samples, tenure, departed, pending = [], [], {}, set(), {}
    last = previous = None
    for club, stamp in points:
        try:
            validate_club(club, tag)
        except BrawlAPIError:
            previous = None
            if stamp >= start:
                samples.append((stamp, None))
            continue
        current = roster(club)
        if stamp >= start:
            samples.append((stamp, len(club['members'])))
        if previous is None or not timedelta(0) < stamp - last <= gap:
            pending, tenure, departed = {}, {}, set()
        else:
            for key, (member, lower, upper) in pending.items():
                if key not in current:
                    events.append((lower, upper, member, "Départ confirmé", None))
                    departed.add(key)
                    tenure.pop(key, None)
            for key, member in current.items():
                if key not in previous and key not in pending:
                    label = "Retour" if key in departed else "Arrivée"
                    events.append((last, stamp, member, label, None))
                    tenure[key] = (last, stamp)
                elif key in previous and previous[key]["role"] != member["role"]:
                    events.append((last, stamp, member, "Changement de rôle", previous[key]["role"]))
                elif key in pending:
                    tenure[key] = (None, stamp)
            pending = {k: (m, last, stamp) for k, m in previous.items() if k not in current}
        for key in current:
            tenure.setdefault(key, (None, stamp))
        previous, last = current, stamp
    return dict(tenure=tenure if previous is not None else {}, headcount=curve(samples, gap),
                movements=[e for e in reversed(events) if e[1] >= start])


def history(path, tag, points, minutes, days):
    now = utcnow()
    return dict(boards=rankings(path, tag, days, now), history_days=days,
                **movements(points, tag, minutes, now - timedelta(days=days)))
