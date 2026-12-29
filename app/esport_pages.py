"""Parcours publics et de gestion, distincts de /admin/esport."""
import asyncio
import sqlite3

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from app import esport, esport_analytics, esport_views
from app.account_pages import current_session, read_account_form, require_csrf
from app.admin_pages import PRIVATE_HEADERS
from app.esport_advice import PAGE_SIZE


def esport_router(templates):
    router = APIRouter(prefix="/esport")

    def render(request, view, status=200, **context):
        return templates.TemplateResponse(
            request=request, name="esport.html", status_code=status, headers=PRIVATE_HEADERS,
            context=dict(view=view, roles=esport.ROLES, **context))

    def login():
        return RedirectResponse("/connexion", status_code=303, headers=PRIVATE_HEADERS)

    def read(request, view, function, *args):
        try:
            return render(request, view, **function(*args))
        except sqlite3.Error:
            return render(request, "error", 503, error="Lecture indisponible. Réessaie plus tard.")
        except HTTPException as error:
            return render(request, "error", error.status_code, error=error.detail)

    @router.get("")
    @router.get("/mes-organisations")
    def esport_directory(request: Request, page: int = Query(1, ge=1, le=1000000)):
        mine = request.url.path.endswith("/mes-organisations")
        session = current_session(request)
        if mine and not session:
            return login()
        return read(request, "directory", esport_views.directory,
                    request.app.state.collector.archive_path, session, mine, page)

    @router.get("/creer")
    def esport_create(request: Request):
        return render(request, "create") if current_session(request) else login()

    @router.get("/o/{slug}")
    def esport_organization(request: Request, slug: str):
        return read(request, "organization", esport_views.detail,
                    request.app.state.collector, current_session(request), slug)

    @router.get("/o/{slug}/rosters/{roster_id}")
    def esport_roster(request: Request, slug: str, roster_id: int):
        return read(request, "roster", esport_views.detail,
                    request.app.state.collector, current_session(request), slug, roster_id)

    @router.get("/o/{slug}/rosters/{roster_id}/coach")
    def esport_coach(request: Request, slug: str, roster_id: int, period: str = "30",
                     kind: str = "trophy", detail: int = Query(0, ge=0, le=6),
                     page: int = Query(1, ge=1, le=10000)):
        session = current_session(request)
        if not session:
            return login()
        try:
            data = esport_analytics.report(request.app.state.collector.archive_path, session,
                                           slug, roster_id, period, kind)
        except sqlite3.Error:
            return render(request, "error", 503, error="Archives indisponibles. Réessaie plus tard.")
        except HTTPException as error:
            return render(request, "error", error.status_code, error=error.detail)
        tables = data["summary"]["tables"]
        title, rows, unit = tables[detail]
        pages = max(1, (len(rows)+PAGE_SIZE-1)//PAGE_SIZE)
        page = min(page, pages)
        url = f"/esport/o/{slug}/rosters/{roster_id}"
        return templates.TemplateResponse(
            request=request, name="esport_coach.html", headers=PRIVATE_HEADERS,
            context=dict(data, roster_url_coach=url, detail=detail, title=title, unit=unit,
                         rows=rows[(page-1)*PAGE_SIZE:page*PAGE_SIZE], page=page, pages=pages))

    @router.post("")
    @router.post("/o/{slug}")
    async def esport_change(request: Request):
        session = current_session(request)
        if not session:
            return login()
        try:
            fields = await read_account_form(request, max_fields=10)
            require_csrf(fields, session.csrf_token)
            url = await asyncio.to_thread(esport.change, request.app.state.collector.archive_path,
                                          session, request.path_params.get("slug"), fields)
        except HTTPException as error:
            return render(request, "error", error.status_code, error=error.detail)
        except sqlite3.IntegrityError:
            return render(request, "error", 409, error="Ce roster, membre ou accès existe déjà.")
        except sqlite3.Error:
            return render(request, "error", 503, error="Enregistrement indisponible. Réessaie plus tard.")
        return RedirectResponse(url, status_code=303, headers=PRIVATE_HEADERS)

    return router
