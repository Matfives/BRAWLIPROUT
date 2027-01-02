"""Agrégats indépendants de SQLite et du rendu HTML."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from math import sqrt

from app.battle_stats import BattleResults
from app.presentation import present_mode

from .series import Series


def select(groups, query, start, end):
    hero, foe = query["brawler"], query["opponent"]
    for group in groups:
        head = group.rounds[0]
        if ((hero and str(head.hero or "") != hero)
                or (foe and all(str(key) != foe for key in head.foes))
                or (query["mode"] and head.mode != query["mode"])
                or (query["map"] and head.arena != query["map"])
                or (query["season"] and str(head.context.season) != query["season"])
                or (query["elo"] and band(head.context.elo) != query["elo"])):
            continue
        if start is None:
            yield group
            continue
        inside = tuple(r for r in group.rounds if r.at and start <= r.at <= end)
        if inside:
            yield group if len(inside) == len(group.rounds) else Series(inside, reason="Hors période en partie")


def band(elo):
    return "" if elo is None else str(elo // 1000 * 1000)


def results(values):
    return BattleResults.from_counts(Counter(values))


def summary(groups):
    rounds = results(r.result for g in groups for r in g.rounds)
    series = results(g.outcome for g in groups if g.kind)
    scores = Counter()
    opening = defaultdict(Counter)
    covered = run = 0
    streaks = Counter()
    previous = None
    for g in groups:
        if not g.kind:
            previous = None
            continue
        covered += len(g.rounds)
        current = (g.outcome, g.rounds[0].context.boundary)
        run = run+1 if previous == current else 1
        previous = current
        streaks[g.outcome] = max(streaks[g.outcome], run)
        if g.kind == "BO3":
            scores[g.score] += 1
            decisive = [r.result for r in g.rounds if r.result != "draw"]
            opening[decisive[0]][g.outcome] += 1
            if len(decisive) == 3:
                opening["final"][g.outcome] += 1
    return dict(rounds=rounds, series=series, scores=scores, bo3=sum(scores.values()),
                unresolved=len(groups)-series.total, covered=covered, streaks=streaks,
                conversion=BattleResults.from_counts(opening["victory"]),
                comeback=BattleResults.from_counts(opening["defeat"]),
                final=BattleResults.from_counts(opening["final"]))


@dataclass(frozen=True)
class Row:
    picks: tuple[int, ...]
    label: str
    stats: BattleResults
    lower: float
    upper: float
    key: str = ""

    @property
    def confidence(self):
        n = self.stats.decisive
        return "Insuffisant" if n < 5 else "Limité" if n < 20 else "Documenté"


def row(picks, label, counts, key=""):
    stats = BattleResults.from_counts(counts)
    n = stats.decisive
    if not n:
        return Row(picks, label, stats, 0, 1, key)
    p, z = stats.victories/n, 1.96
    center = p + z*z/(2*n)
    radius = z*sqrt((p*(1-p)+z*z/(4*n))/n)
    scale = 1+z*z/n
    return Row(picks, label, stats, (center-radius)/scale, (center+radius)/scale, key)


def ranking(rows, *, both=True):
    eligible = [r for r in rows if r.stats.decisive >= 5]
    best = [r for r in eligible if not both or r.stats.winrate > 50]
    worst = [r for r in eligible if r.stats.winrate < 50]
    return dict(best=sorted(best, key=lambda r: (-r.lower, -r.stats.decisive, r.label))[:5],
                worst=sorted(worst, key=lambda r: (r.upper, -r.stats.decisive, r.label))[:5],
                detail=sorted(rows, key=lambda r: (-r.stats.decisive, r.label)))


def encounters(groups, unit):
    for group in groups:
        if unit == "round":
            for entry in group.rounds:
                yield entry, entry.result
        elif group.kind:
            yield group.rounds[0], group.outcome


def matchups(groups, unit, names, selected=''):
    foes, pairs = defaultdict(Counter), defaultdict(Counter)
    for r, outcome in encounters(groups, unit):
        for opponent in set(r.foes):
            if selected and str(opponent) != selected:
                continue
            foes[opponent][outcome] += 1
            pairs[r.hero, opponent][outcome] += 1
    rows = [row((key,), names[key], counts) for key, counts in foes.items()]
    detail = [row((hero, foe), f"{names[hero]} face à {names[foe]}", counts)
              for (hero, foe), counts in pairs.items()]
    return dict(opponents=ranking(rows), pairs=ranking(detail)["detail"])


def compositions(groups, unit, names):
    allies, enemies, duos = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    for r, outcome in encounters(groups, unit):
        if r.allies and r.foes:
            allies[r.allies][outcome] += 1
            enemies[r.foes][outcome] += 1
            for pair in set(combinations(r.allies, 2)):
                duos[pair][outcome] += 1

    def teams(counts, both=True):
        return ranking([row(team, " · ".join(names[key] for key in team), values)
                        for team, values in counts.items()], both=both)

    return dict(allies=teams(allies), enemies=teams(enemies), duos=teams(duos, False))


def performances(groups, unit, names, zone):
    heroes, modes, maps, dates = (defaultdict(Counter) for _ in range(4))
    for r, outcome in encounters(groups, unit):
        if r.hero:
            heroes[r.hero][outcome] += 1
        if r.mode:
            modes[r.mode][outcome] += 1
        if r.arena:
            maps[r.arena, r.mode][outcome] += 1
        if r.at:
            dates[r.at.astimezone(zone).date()][outcome] += 1
    return dict(
        heroes=ranking([row((k,), names[k], c, str(k)) for k, c in heroes.items()], both=False),
        modes=ranking([row((), present_mode(k), c, k) for k, c in modes.items()], both=False),
        maps=ranking([row((), f"{arena} · {present_mode(mode)}", c, arena)
                      for (arena, mode), c in maps.items()], both=False),
        trend=[(d, BattleResults.from_counts(c)) for d, c in sorted(dates.items())[-10:]],
    )


def options(groups, names):
    heroes, foes, modes, maps, seasons, bands = (set() for _ in range(6))
    for group in groups:
        r = group.rounds[0]
        if r.hero:
            heroes.add(r.hero)
        foes.update(r.foes)
        if r.mode:
            modes.add(r.mode)
        if r.arena:
            maps.add(r.arena)
        if r.context.season is not None:
            seasons.add(r.context.season)
        if r.context.elo is not None:
            bands.add(int(band(r.context.elo)))

    def picks(keys):
        return {str(k): names[k] for k in sorted(keys, key=names.get)}

    return dict(brawler=picks(heroes), opponent=picks(foes),
                mode={m: present_mode(m) for m in sorted(modes, key=present_mode)},
                map={m: m for m in sorted(maps)}, season={str(s): f"Saison {s}" for s in sorted(seasons, reverse=True)},
                elo={str(e): f"{e} – {e+999}" for e in sorted(bands)})
