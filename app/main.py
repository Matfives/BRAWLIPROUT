"""Page locale : profil et cinq dernières parties, récupérés à chaque visite."""

import asyncio
import sqlite3
from datetime import datetime
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.battle_archive import ARCHIVE_DB, read_archive, save_battles
from app.brawl_api import BrawlAPIError, BrawlClient
from app.config import ROOT_DIR, ConfigurationError, Settings
from app.presentation import PARIS, present_battles, present_profile, present_trophy_progress
from app.trophy_history import save_trophy_points

app = FastAPI(title="BRAWLIPROUT", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT_DIR / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT_DIR / "app" / "templates")


async def get_http_client():
    async with httpx.AsyncClient() as client:
        yield client


async def fetch_section(coroutine):
    try:
        return await coroutine, None
    except BrawlAPIError as error:
        return None, str(error)


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, client: Annotated[httpx.AsyncClient, Depends(get_http_client)]):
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
    }
    try:
        settings = Settings.load()
    except ConfigurationError as error:
        context["config_error"] = str(error)
    else:
        context["player_tag"] = settings.player_tag
        api = BrawlClient(client, settings)
        (profile, profile_error), (items, battles_error) = await asyncio.gather(
            fetch_section(api.profile()), fetch_section(api.battlelog())
        )
        context["profile_error"] = profile_error
        context["battles_error"] = battles_error
        if profile is not None or items is not None:
            context["fetched_at"] = datetime.now(PARIS).strftime("%d/%m/%Y à %H:%M:%S")
        if profile is not None:
            context["profile"] = present_profile(profile)
            try:
                progress = await asyncio.to_thread(
                    save_trophy_points, ARCHIVE_DB, settings.player_tag, profile
                )
            except sqlite3.Error:
                context["trophy_progress"] = "Suivi des trophées indisponible."
            else:
                if progress is not None:
                    context["trophy_progress"] = present_trophy_progress(
                        progress.delta, progress.started_at, progress.only_baseline
                    )
        try:
            if items is None:
                context["archive_count"], items = await asyncio.to_thread(
                    read_archive, ARCHIVE_DB, settings.player_tag
                )
            else:
                context["archive_count"] = await asyncio.to_thread(
                    save_battles, ARCHIVE_DB, settings.player_tag, items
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
