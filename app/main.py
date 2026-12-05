"""Tableau de bord local et liste des brawlers."""

import asyncio
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.battle_archive import ARCHIVE_DB, read_archive
from app.collection import CollectionResult, Collector, collect_periodically
from app.config import ROOT_DIR, ConfigurationError, Settings, load_collect_interval
from app.presentation import (
    BRAWLER_SORT_OPTIONS,
    PARIS,
    format_number,
    present_battles,
    present_brawlers,
    present_profile,
    present_trophy_progress,
)
from app.trophy_history import read_brawler_progress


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
templates.env.filters["paris_date"] = lambda date: date.astimezone(PARIS).strftime("%d/%m/%Y")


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


@app.get("/brawlers", response_class=HTMLResponse)
async def brawler_roster(request: Request, q: str = "", sort: str = "trophies"):
    profile = None
    profile_error = None
    progress_by_id = {}
    progress_error = False
    query = q.strip()
    if sort not in BRAWLER_SORT_OPTIONS:
        sort = "trophies"

    try:
        settings = Settings.load()
    except ConfigurationError as error:
        profile_error = str(error)
    else:
        collector = request.app.state.collector
        result = await collector.profile_result(settings.player_tag)
        if result is not None:
            profile = result.profile
            profile_error = result.profile_error
        if profile is not None:
            try:
                progress_by_id = await asyncio.to_thread(
                    read_brawler_progress, collector.archive_path, settings.player_tag
                )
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
            "sort_options": BRAWLER_SORT_OPTIONS,
        },
        headers={"Cache-Control": "no-store"},
    )
