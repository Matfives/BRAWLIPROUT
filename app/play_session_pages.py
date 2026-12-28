"""Pages personnelles, sans route publique ni URL de partage."""
import sqlite3

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.config import withdrawn
from app.play_sessions import KINDS, OUTCOMES, report
from app.presentation import PARIS

PRIVATE = {"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow",
           "Referrer-Policy": "no-referrer"}


def _read(request, **options):
    tag = request.state.player_scope.tag
    try:
        data = report(request.app.state.collector.archive_path, tag, **options)
        if withdrawn(tag):
            raise LookupError
        return data
    except LookupError:
        raise HTTPException(404, "Session indisponible.", headers=PRIVATE) from None
    except sqlite3.Error:
        raise HTTPException(503, "Archives momentanément indisponibles.", headers=PRIVATE) from None


def _stamp(t):
    return t.astimezone(PARIS).strftime("%d/%m/%Y · %H:%M")


def _sharing(s):
    # Liste blanche indépendante des tableaux privés. Aucun identifiant de compte ni participant.
    r = s["results"]
    return dict(date=_stamp(s["start"]), kind=KINDS[s["kind"]], minutes=s["minutes"],
                wins=r.victories, losses=r.defeats, draws=r.draws, unknown=r.unknown,
                trophies=s["trophies"], elo=s["elo"]["delta"] if s["elo"] else None,
                line=s["line"])


def play_session_router(templates):
    router = APIRouter(prefix="/sessions-jeu")

    @router.get("")
    def session_list(request: Request, days: int = 30, kind: str = "", page: int = 1, pick: str = ""):
        days = days if days in (7, 30, 90, 0) else 30
        kind = kind if kind in KINDS else ""
        data = _read(request, days=days, kind=kind, page=page)
        if pick:
            data["picked"] = _read(request, keys=[pick])["details"][0]
        return templates.TemplateResponse(request=request, name="play_sessions.html", headers=PRIVATE,
            context=dict(data, days=days, kind=kind, kinds=KINDS, stamp=_stamp))

    @router.get("/{key}")
    def session_detail(request: Request, key: str, compare: str = ""):
        data = _read(request, keys=[key, compare] if compare else [key])
        return templates.TemplateResponse(request=request, name="play_sessions.html", headers=PRIVATE,
            context=dict(data, kinds=KINDS, outcomes=OUTCOMES, stamp=_stamp))

    @router.get("/{key}/resume")
    def session_summary(request: Request, key: str):
        session = _read(request, keys=[key])["details"][0]
        return JSONResponse(_sharing(session), headers=PRIVATE)

    return router
