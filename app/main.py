"""Tableau de bord local, fiches des brawlers et historique classé."""

import asyncio
import sqlite3
from contextlib import asynccontextmanager
from urllib.parse import urlencode

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.battle_archive import (
    ARCHIVE_DB,
    RANKED_HISTORY_LIMIT,
    read_archive,
    read_brawler_battles,
)
from app.collection import CollectionResult, Collector, collect_periodically
from app.config import ROOT_DIR, ConfigurationError, Settings, load_collect_interval, load_player_tag
from app.presentation import (
    BRAWLER_SORT_OPTIONS,
    PARIS,
    format_number,
    format_percent,
    present_battles,
    present_brawlers,
    present_profile,
    present_trophy_progress,
)
from app.ranked_stats import COMPARISON_SORTS, RANKED_PERIODS, RankedFilters, read_ranked_report
from app.trophy_chart import present_trophy_chart
from app.trophy_history import BrawlerHistory, read_brawler_history, read_brawler_progress

BRAWLER_PERIODS = {
    "7": ("7 jours", 7),
    "30": ("30 jours", 30),
    "all": ("Tout le suivi", None),
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    collector = app.state.collector
    schedule = asyncio.create_task(
        collect_periodically(collector, load_collect_interval()), name="brawl-collect-schedule"
    )
    try:
        yield
    finally:
        schedule.cancel()
        await asyncio.gather(schedule, return_exceptions=True)
        await collector.aclose()


app = FastAPI(title="BRAWLIPROUT", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.state.collector = Collector(ARCHIVE_DB)
app.mount("/static", StaticFiles(directory=ROOT_DIR / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT_DIR / "app" / "templates")
templates.env.filters["format_number"] = format_number
templates.env.filters["format_percent"] = format_percent
templates.env.filters["paris_date"] = lambda date: date.astimezone(PARIS).strftime("%d/%m/%Y")
templates.env.filters["paris_datetime"] = lambda date: date.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M:%S")


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, refresh: bool = False):
    context = {
        "profile": None,
        "battles": [],
        "player_tag": None,
        "config_error": None,
        "profile_error": None,
        "battles_error": None,
        "archive_count": None,
        "archive_error": False,
        "trophy_progress": None,
        "fetched_at": None,
        "collection_in_progress": False,
    }
    try:
        settings = Settings.load()
    except ConfigurationError as error:
        context["config_error"] = str(error)
    else:
        context["player_tag"] = settings.player_tag
        collector = request.app.state.collector
        collecting = collector.is_collecting(settings.player_tag)
        result = collector.latest(settings.player_tag)
        if refresh or (result is None and not collecting):
            result = await collector.collect(settings, "manuelle")
        else:
            context["collection_in_progress"] = collecting
            if result is None:
                result = CollectionResult()
        context["profile_error"] = result.profile_error
        context["battles_error"] = result.battles_error
        context["archive_count"] = result.archive_count
        context["archive_error"] = result.archive_error
        if result.fetched_at is not None:
            context["fetched_at"] = result.fetched_at.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M:%S")
        if result.profile is not None:
            context["profile"] = present_profile(result.profile)
        if result.trophy_error:
            context["trophy_progress"] = "Suivi des trophées indisponible."
        elif result.trophy_progress is not None:
            progress = result.trophy_progress
            context["trophy_progress"] = present_trophy_progress(
                progress.delta, progress.started_at, progress.only_baseline
            )
        items = result.items
        if items is None:
            try:
                context["archive_count"], items = await asyncio.to_thread(
                    read_archive, collector.archive_path, settings.player_tag
                )
            except sqlite3.Error:
                context["archive_error"] = True
        if items is not None:
            context["battles"] = present_battles(items, settings.player_tag)

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context=context,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/ranked", response_class=HTMLResponse)
async def ranked_history(
    request: Request,
    period: str = "all",
    brawler: str = "",
    mode: str = "",
    map_name: str = Query("", alias="map"),
    comparison_sort: str = "volume",
):
    filters = RankedFilters(
        period=period if period in RANKED_PERIODS else "all",
        brawler=brawler.strip(),
        mode=mode.strip(),
        map_name=map_name.strip(),
    )
    if comparison_sort not in COMPARISON_SORTS:
        comparison_sort = "volume"
    context = {
        "battles": [],
        "report": None,
        "config_error": None,
        "archive_error": False,
        "filters": filters,
        "period_options": {key: label for key, (label, _) in RANKED_PERIODS.items()},
        "comparison_sort": comparison_sort,
        "comparison_sorts": COMPARISON_SORTS,
    }
    try:
        player_tag = load_player_tag()
    except ConfigurationError as error:
        context["config_error"] = str(error)
    else:
        try:
            report = await asyncio.to_thread(
                read_ranked_report,
                request.app.state.collector.archive_path,
                player_tag,
                filters,
                comparison_sort=comparison_sort,
            )
        except sqlite3.Error:
            context["archive_error"] = True
        else:
            context["report"] = report
            context["map_options"] = {name: name for name in report.maps}
            context["battles"] = present_battles(
                report.recent, player_tag, limit=RANKED_HISTORY_LIMIT, show_rank=False
            )

    return templates.TemplateResponse(
        request=request,
        name="ranked.html",
        context=context,
        headers={"Cache-Control": "no-store"},
    )


def _roster_params(query: str, sort: str) -> dict[str, str]:
    params = {}
    if query.strip():
        params["q"] = query.strip()
    if sort in BRAWLER_SORT_OPTIONS and sort != "trophies":
        params["sort"] = sort
    return params


async def _cached_profile(collector: Collector) -> tuple[str | None, dict | None, str | None]:
    try:
        settings = Settings.load()
    except ConfigurationError as error:
        return None, None, str(error)
    result = await collector.profile_result(settings.player_tag)
    if result is None:
        return settings.player_tag, None, None
    return settings.player_tag, result.profile, result.profile_error


@app.get("/brawlers", response_class=HTMLResponse)
async def brawler_roster(request: Request, q: str = "", sort: str = "trophies"):
    list_params = _roster_params(q, sort)
    query = list_params.get("q", "")
    sort = list_params.get("sort", "trophies")
    collector = request.app.state.collector
    player_tag, profile, profile_error = await _cached_profile(collector)
    progress_by_id = {}
    progress_error = False
    if profile is not None and player_tag is not None:
        try:
            progress_by_id = await asyncio.to_thread(read_brawler_progress, collector.archive_path, player_tag)
        except sqlite3.Error:
            progress_error = True

    brawlers = (
        present_brawlers(profile, query=query, sort=sort, progress_by_id=progress_by_id)
        if profile is not None else []
    )

    return templates.TemplateResponse(
        request=request,
        name="brawlers.html",
        context={
            "profile": present_profile(profile) if profile is not None else None,
            "profile_error": profile_error,
            "progress_error": progress_error,
            "brawlers": brawlers,
            "query": query,
            "sort": sort,
            "list_params": list_params,
            "sort_options": BRAWLER_SORT_OPTIONS,
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/brawlers/{brawler_id}", response_class=HTMLResponse)
async def brawler_detail(
    request: Request, brawler_id: str, q: str = "", sort: str = "trophies", period: str = "7"
):
    list_params = _roster_params(q, sort)
    roster_url = request.url_for("brawler_roster").path
    if list_params:
        roster_url += "?" + urlencode(list_params)
    context = {"roster_url": roster_url, "list_params": list_params}
    period = period if period in BRAWLER_PERIODS else "7"
    collector = request.app.state.collector

    try:
        selected_id = int(brawler_id)
    except ValueError:
        selected_id = 0

    player_tag, profile, profile_error = None, None, None
    if selected_id > 0:
        player_tag, profile, profile_error = await _cached_profile(collector)
    if selected_id > 0 and profile is None:
        return templates.TemplateResponse(
            request=request,
            name="brawler_unavailable.html",
            context={**context, "profile_unavailable": True, "profile_error": profile_error},
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )

    brawler = None
    if profile is not None:
        brawler = next((entry for entry in present_brawlers(profile) if entry["id"] == selected_id), None)
    if brawler is None:
        return templates.TemplateResponse(
            request=request,
            name="brawler_unavailable.html",
            context=context,
            status_code=404,
            headers={"Cache-Control": "no-store"},
        )

    history, items = BrawlerHistory(), []
    history_error, battles_error = False, False
    try:
        history = await asyncio.to_thread(
            read_brawler_history, collector.archive_path, player_tag, selected_id, days=BRAWLER_PERIODS[period][1]
        )
    except sqlite3.Error:
        history_error = True
    try:
        items = await asyncio.to_thread(
            read_brawler_battles, collector.archive_path, player_tag, selected_id, brawler["name"]
        )
    except sqlite3.Error:
        battles_error = True

    return templates.TemplateResponse(
        request=request,
        name="brawler_detail.html",
        context={
            **context,
            "brawler": brawler,
            "period": period,
            "periods": BRAWLER_PERIODS,
            "history": history,
            "chart": present_trophy_chart(history.points),
            "history_error": history_error,
            "battles": present_battles(items, player_tag, limit=10),
            "battles_error": battles_error,
        },
        headers={"Cache-Control": "no-store"},
    )
