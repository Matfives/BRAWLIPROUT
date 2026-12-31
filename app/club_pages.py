import asyncio
import sqlite3

from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.account_pages import NO_STORE, current_session, read_account_form, require_csrf
from app.brawl_api import BrawlAPIError
from app.club_history import history
from app.club_stats import observations, report, roster
from app.daily import request_day
from app.clubs import change, option, preferences
from app.config import ConfigurationError, normalize_tag


def club_tag(value):
    try:
        tag = normalize_tag(value)
    except ConfigurationError:
        raise ValueError from None
    if not 3 <= len(tag) <= 16:
        raise ValueError
    return tag


def club_router(templates):
    router = APIRouter()

    @router.api_route("/clubs", methods=["GET", "HEAD"])
    @router.get("/clubs/{code}")
    async def show(request: Request, code: str = "", tag: str | None = None, days: str = "7"):
        if request.method == "HEAD" and (code or tag is not None):
            # Le HEAD éditorial ne doit jamais provoquer de recherche de club.
            raise HTTPException(405, headers={"Allow": "GET"})
        service = request.app.state.collector.clubs
        session = await asyncio.to_thread(current_session, request)
        day = request_day(request, days)
        days = day.key if day else int(days) if days in ("1", "7", "30") else 7
        context = dict(days=days, rush_day=day, interval=service.interval, limit=option("USER_LIMIT", 3), saved={},
                       roles={"president": "Président", "vicePresident": "Vice-président",
                              "senior": "Aîné", "member": "Membre"})
        status = 200
        try:
            if session:
                context["saved"] = await asyncio.to_thread(preferences, service.path, session.account.id)
            if code or tag is not None:
                key = club_tag(code or tag)
                if code != key[1:]:
                    suffix = "&" + urlencode({"tz": day.zone.key}) if day else ""
                    return RedirectResponse(f"/clubs/{key[1:]}?days={days}{suffix}", 303, headers=NO_STORE)
                points = await asyncio.to_thread(observations, service.path, key)
                active = key in await asyncio.to_thread(preferences, service.path)
                context.update(key=key, pref=context["saved"].get(key, {}), active_tracking=active)
                browsing = "history" in request.query_params
                cached = service.cache.get(key) if browsing else None
                if not points and (day or (browsing and not cached)):
                    context["error"] = "Aucun relevé de club archivé pour cette analyse."
                    return templates.TemplateResponse(request=request, name="clubs.html", context=context, headers=NO_STORE)
                if (day or active or browsing) and points:
                    club, stamp = points[-1]
                elif cached:
                    club, stamp = cached[1]
                else:
                    try:
                        club, stamp = await service.fetch(key)
                    except (BrawlAPIError, ConfigurationError):
                        if not points:
                            raise
                        club, stamp = points[-1]
                        context["error"] = "Actualisation indisponible. Dernier relevé connu."
                club = dict(club, members=list(roster(club).values()))
                context.update(await asyncio.to_thread(report, service.path, club, points, days, day=day))
                period = request.query_params.get("history", "7")
                span = int(period) if period in ("1", "7", "30", "90") else 7
                context.update(await asyncio.to_thread(history, service.path, key, points, service.interval, span))
                context.update(club=club, stamp=stamp)
        except ConfigurationError:
            context["error"], status = "Service de clubs indisponible.", 503
        except ValueError:
            context["error"], status = "Tag de club invalide.", 422
        except BrawlAPIError as error:
            status = error.status_code or 503
            context["error"] = str(error) if status in (404, 429) else "Club temporairement indisponible."
        except sqlite3.Error:
            context["error"], status = "Archive temporairement indisponible.", 503
        return templates.TemplateResponse(request=request, name="clubs.html", context=context,
                                          status_code=status, headers=NO_STORE)

    @router.post("/clubs/{code}")
    async def update(request: Request, code: str):
        session = await asyncio.to_thread(current_session, request)
        if not session:
            return RedirectResponse("/connexion", 303, headers=NO_STORE)
        form = await read_account_form(request)
        require_csrf(form, session.csrf_token)
        service = request.app.state.collector.clubs
        action = form.get("action")
        if action not in ("follow", "stop", "favorite", "remove"):
            raise HTTPException(422, "Action inconnue.")
        try:
            key = club_tag(code)
            if action == "follow":
                service.reserve_activation(session.account.id)
            observation = None
            if action in ("favorite", "follow"):
                if key in await asyncio.to_thread(preferences, service.path):
                    points = await asyncio.to_thread(observations, service.path, key)
                    observation = points[-1] if points else None
                if not observation:
                    observation = await service.fetch(key)
            await asyncio.to_thread(change, service.path, session.token, key, action, observation)
        except (BrawlAPIError, ConfigurationError, sqlite3.Error) as error:
            status = getattr(error, "status_code", None) or 503
            message = str(error) if status in (404, 429) else "Club temporairement indisponible."
            return templates.TemplateResponse(request=request, name="clubs.html", headers=NO_STORE,
                status_code=status, context=dict(error=message, interval=service.interval, limit=option("USER_LIMIT", 3)))
        except ValueError as error:
            return templates.TemplateResponse(request=request, name="clubs.html", headers=NO_STORE, status_code=409,
                context=dict(error=str(error) or "Tag invalide.", interval=service.interval, limit=option("USER_LIMIT", 3)))
        return RedirectResponse(f"/clubs/{key[1:]}", 303, headers=NO_STORE)

    return router
