"""Sélection et modèle de présentation du tableau de bord."""

from datetime import datetime, timedelta, timezone

from app.presentation import PARIS
from app.ranked_history import RankedHistory
from app.ranked_stats import RANKED_PERIODS
from app.trophy_chart import present_trophy_chart
from app.trophy_history import TrophyPoint

from . import analysis
from .archive import snapshot

TABS = dict(overview="Vue d’ensemble", performance="Performances", matchups="Matchups",
            teams="Compositions", history="Historique")


def profile(timeline, start, end, season):
    samples = [p for p in timeline.samples if (not start or start <= p.at <= end)
               and (not season or str(p.season) == season)]
    delta = None
    if (len(samples) > 1 and samples[0].season is not None
            and all(p.season == samples[0].season and p.elo is not None for p in samples)):
        delta = samples[-1].elo - samples[0].elo
    breaks = frozenset(b.at for a, b in zip(samples, samples[1:])
                       if b.season != a.season or b.season is None)
    latest = timeline.samples[-1] if timeline.samples else None
    return RankedHistory(latest.rank if latest else "", latest.elo if latest else None,
                         latest.at if latest else None, tuple(TrophyPoint(p.at, p.elo) for p in samples),
                         breaks, delta)


def ranked_dashboard(path, tag, filters, params, day, page, now=None):
    tab = params.get("tab", "overview")
    if tab not in TABS:
        tab = "overview"
    unit = params.get("unit")
    if unit not in ("round", "series"):
        unit = "series"
    groups, timeline, names, choices, totals = snapshot(path, tag)
    query = dict(period=filters.period, mode=filters.mode, map=filters.map_name,
                 brawler=filters.brawler, unit=unit, tab=tab)
    for key in ("season", "opponent", "elo"):
        query[key] = params.get(key, "").strip()
    days = RANKED_PERIODS[filters.period][1]
    end = now or datetime.now(timezone.utc)
    start = end - timedelta(days=days) if days else None
    if day:
        start, end = day.window
    selected = groups
    if start or any(query[key] for key in choices):
        selected = list(analysis.select(groups, query, start, end))
        totals = analysis.summary(selected)
    history = profile(timeline, start, end, query["season"])
    zone = day.zone if day else PARIS
    data = dict(tabs=TABS, tab=tab, query=query, unit=unit, choices=choices, names=names,
                best_rank=timeline.best, history=history, has_archive=bool(groups),
                zone=zone, stats=totals)
    if tab == "overview":
        data["chart"] = present_trophy_chart(history.points, breaks=history.season_breaks, day=day)
    elif tab == "performance":
        data.update(analysis.performances(selected, unit, names, zone))
    elif tab == "matchups":
        data.update(analysis.matchups(selected, unit, names, query['opponent']))
    elif tab == "teams":
        data.update(analysis.compositions(selected, unit, names))
    else:
        pages = max(1, (len(selected)+19)//20)
        page = min(max(1, page), pages)
        offset = len(selected)-(page-1)*20
        data.update(page=page, pages=pages, journal=selected[max(0, offset-20):offset][::-1],
                    labels={"victory": "Victoire", "defeat": "Défaite", "draw": "Égalité", "unknown": "Inconnu"})
    return data
