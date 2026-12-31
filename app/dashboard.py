"""Vue personnelle sur les seules observations archivées, sans collecte ni écriture."""

import json
from collections import Counter, defaultdict
from contextlib import closing, nullcontext
from datetime import datetime, timedelta, timezone

from app.battle_archive import RANKED_BATTLE_TYPES, trophy_results_by_brawler
from app.battle_stats import BattleResults, battle_outcome
from app.battle_types import grouped_trophy_mode, is_trophy_battle
from app.club_stats import tables
from app.game_images import rank_info
from app.presentation import PARIS, as_dict, battle_mode, present_mode
from app.ranked_history import RankedHistory, day_rankings
from app.sqlite_backup import open_read_only
from app.trophy_history import TrophyPoint, daily_brawlers, select_account_trophy_period
from app.account_prestige_trophies import AccountPrestigeTrophyHistory
from app.trophy_map_stats import MODE_LABELS
from app.weekly import PRESTIGE, RANKS, TROPHIES, WEEK

DAY = timedelta(days=1)


def stamp(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def readings(db, names, tag, table, start, end):
    if table not in names:
        return []
    prior = db.execute(f"""SELECT recorded_at, trophies FROM {table}
                          WHERE player_tag=? AND recorded_at<? AND trophies IS NOT NULL
                          ORDER BY recorded_at DESC, rowid DESC LIMIT 1""", (tag, stamp(start))).fetchall()
    rows = db.execute(f"""SELECT recorded_at, trophies FROM {table}
                          WHERE player_tag=? AND recorded_at BETWEEN ? AND ?
                          ORDER BY recorded_at, rowid""", (tag, stamp(start), stamp(end)))
    return [TrophyPoint(datetime.fromisoformat(t), value) for t, value in (*prior, *rows)]


def daily_history(db, names, tag, day, prestige=False):
    points = readings(db, names, tag, PRESTIGE if prestige else TROPHIES, *day.window) if db else []
    # Un point antérieur seul ne démontre ni activité ni stagnation.
    if not any(p.recorded_at >= day.start and p.trophies is not None for p in points):
        points = [p for p in points if p.recorded_at >= day.start]
    history = select_account_trophy_period(tuple(points), cutoff=day.start)
    if prestige:
        return AccountPrestigeTrophyHistory(history.points, history.variation, history.coverage,
                                           last_observation=points[-1] if points else None)
    return history


def read_day(path, tag, day, *, overview=False, prestige=False):
    counts = Counter()
    rank = RankedHistory()
    with closing(open_read_only(path)) if path.is_file() else nullcontext() as db:
        names = set()
        if db:
            db.execute("BEGIN")
            names = tables(db)
        history = daily_history(db, names, tag, day, prestige)
        if not overview:
            return history
        if RANKS in names:
            rank = day_rankings(db, [tag], day).get(tag, rank)
        if "battles" in names:
            rows = db.execute("""SELECT payload FROM battles
                WHERE player_tag=? AND battle_key BETWEEN ? AND ?""",
                (tag, "time:" + stamp(day.start), "time:" + stamp(day.end)))
            for (raw,) in rows:
                item = as_dict(json.loads(raw))
                counts[battle_outcome(as_dict(item.get("battle")), item.get("event"))] += 1
    return dict(history=history, rank=rank, results=BattleResults.from_counts(counts),
                progress=daily_brawlers(path, tag, day))


def chart_series(points, start):
    """Première observation puis dernier point par date parisienne. Aucune interpolation."""
    history = select_account_trophy_period(tuple(points), cutoff=start)
    window = history.points
    if not window or window[-1].recorded_at < start:
        return {"points": [], "delta": None}
    daily = {}
    for point in window:
        day = point.recorded_at.astimezone(PARIS).date()
        daily[day] = point
    samples = list(daily.values())
    if samples[0] != window[0]:
        samples.insert(0, window[0])
    data = []
    for point in samples:
        local = point.recorded_at.astimezone(PARIS)
        data.append([int(local.timestamp() * 1000), point.trophies, local.strftime("%d/%m/%Y %H:%M"),
                     local.date().toordinal()])
    delta = history.variation.delta
    if window[0].recorded_at == window[-1].recorded_at or window[-1].trophies is None:
        delta = None
    return {"points": data, "delta": delta, "coverage": history.coverage}


def mode_rows(counts):
    rows = []
    for key, outcomes in counts.items():
        name = MODE_LABELS.get(key) or present_mode(key)
        rows.append(dict(key=key, name=name, results=BattleResults.from_counts(outcomes)))
    return sorted(rows, key=lambda row: (-row["results"].total, row["name"], row["key"]))


class Dashboard:
    """Agrégats d'une requête. Le flux des matchs à trophées sert aussi au palmarès."""

    def __init__(self, *, compact=False):
        self.compact = compact
        self.board_time = datetime.now(timezone.utc)
        self.start = self.board_time - WEEK
        self.charts = {days: chart_series([], self.start) for days in (7, 30, 90)}
        self.prestige = chart_series([], self.start)
        self.rank = RankedHistory()
        self.rank_name = self.badge = self.league = ""
        self.results = self.previous = BattleResults.from_counts(Counter())
        self.games_delta = self.rate_delta = None
        self.games = []
        self.rates = []
        self.modes = {(kind, days): [] for kind in ("trophees", "classe") for days in (7, 30)}

    def read(self, path, player_tag, brawlers, *, window):
        self.start, self.board_time = window
        if not path.is_file():
            return trophy_results_by_brawler((), player_tag, brawlers)
        with closing(open_read_only(path)) as db:
            db.execute("BEGIN")
            names = tables(db)
            start = self.start if self.compact else self.board_time - 90 * DAY
            points = readings(db, names, player_tag, TROPHIES, start, self.board_time)
            self.charts = {n: chart_series(points, self.board_time - n * DAY) for n in ((7,) if self.compact else self.charts)}
            prestige = readings(db, names, player_tag, PRESTIGE, self.start, self.board_time)
            self.prestige = chart_series(prestige, self.start)
            if RANKS in names:
                row = db.execute("""SELECT rank_name, elo, last_seen FROM ranked_profile_points
                    WHERE player_tag=? AND last_seen<=? ORDER BY recorded_at DESC LIMIT 1""",
                    (player_tag, stamp(self.board_time))).fetchone()
                if row:
                    self.rank = RankedHistory(row[0], row[1], datetime.fromisoformat(row[2]))
                    self.rank_name, self.badge = rank_info(self.rank.rank)
                    self.league = self.badge.rsplit("/", 1)[-1].removesuffix(".png")
            matches = self._battles(db, player_tag) if "battles" in names else ()
            return trophy_results_by_brawler(matches, player_tag, brawlers)

    def _battles(self, db, tag):
        daily = [Counter() for _ in range(7)]
        previous = Counter()
        modes = {key: defaultdict(Counter) for key in self.modes}
        rows = db.execute("""SELECT battle_time, payload FROM battles
            WHERE player_tag=? AND battle_time BETWEEN ? AND ?""",
            (tag, stamp(self.start if self.compact else self.board_time - 30 * DAY), stamp(self.board_time)))
        for time, raw in rows:
            at = datetime.fromisoformat(time)
            item = as_dict(json.loads(raw))
            battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
            outcome = battle_outcome(battle, event)
            current = at >= self.start
            if current:
                daily[min(6, (at - self.start).days)][outcome] += 1
            elif at >= self.start - WEEK:
                previous[outcome] += 1

            if self.compact:
                if is_trophy_battle(item):
                    yield item
                continue
            if is_trophy_battle(item):
                kind = "trophees"
                mode = grouped_trophy_mode(battle, event)
                if current:
                    yield item
            elif battle.get("type") in RANKED_BATTLE_TYPES:
                kind, mode = "classe", battle_mode(battle, event)
            else:
                continue
            modes[kind, 30][mode or "unknown"][outcome] += 1
            if current:
                modes[kind, 7][mode or "unknown"][outcome] += 1

        self.modes = {key: mode_rows(counts) for key, counts in modes.items()}
        self.results = BattleResults.from_counts(sum(daily, Counter()))
        self.previous = BattleResults.from_counts(previous)
        if self.results.total and self.previous.total:
            self.games_delta = self.results.total - self.previous.total
        if self.results.decisive and self.previous.decisive:
            self.rate_delta = round(self.results.winrate - self.previous.winrate, 1)
        self.games = [day.total() or None for day in daily]
        self.rates = [BattleResults.from_counts(day).winrate for day in daily]
