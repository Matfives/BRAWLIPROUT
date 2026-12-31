"""Pages personnelles, sans route publique ni URL de partage."""
import sqlite3
from threading import BoundedSemaphore
from time import monotonic

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.config import withdrawn
from app.play_sessions import KINDS, OUTCOMES, report
from app.presentation import PARIS
from app.daily import request_day

# Par processus, laisser des threads aux autres pages et une place aux lectures
# courtes même si une requête parcourt tout le journal.
_READS = BoundedSemaphore(2)
_FULL = BoundedSemaphore(1)
READ_SECONDS = 10

PRIVATE = {"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow",
           "Referrer-Policy": "no-referrer"}


def _read(request, **options):
    tag = request.state.player_scope.tag
    full = options.get("days") == 0
    busy = HTTPException(503, "Analyse en cours. Réessaie dans quelques instants.",
                         headers={**PRIVATE, "Retry-After": "5"})
    if not _READS.acquire(blocking=False):
        raise busy
    try:
        if full and not _FULL.acquire(blocking=False):
            raise busy
        try:
            data = report(request.app.state.collector.archive_path, tag,
                          deadline=monotonic() + READ_SECONDS, **options)
        finally:
            if full:
                _FULL.release()
        if withdrawn(tag):
            raise LookupError
        return data
    except LookupError:
        raise HTTPException(404, "Session indisponible.", headers=PRIVATE) from None
    except sqlite3.Error:
        raise HTTPException(503, "Archives momentanément indisponibles.", headers=PRIVATE) from None
    finally:
        _READS.release()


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
    def session_list(request: Request, days: str = "30", kind: str = "", page: int = 1, pick: str = ""):
        day = request_day(request, days)
        days = day.key if day else int(days) if days in ("7", "30", "90", "0") else 30
        kind = kind if kind in KINDS else ""
        data = _read(request, days=days, day=day, kind=kind, page=page)
        if pick:
            data["picked"] = _read(request, keys=[pick])["details"][0]
        return templates.TemplateResponse(request=request, name="play_sessions.html", headers=PRIVATE,
            context=dict(data, rush_day=day, days=days, kind=kind, kinds=KINDS, stamp=day.stamp if day else _stamp))

    @router.get("/{key}")
    def session_detail(request: Request, key: str, compare: str = ""):
        data = _read(request, keys=[key, compare] if compare else [key])
        return templates.TemplateResponse(request=request, name="play_sessions.html", headers=PRIVATE,
            context=dict(data, kinds=KINDS, outcomes=OUTCOMES, stamp=_stamp))

    @router.get("/{key}/resume")
    def session_summary(request: Request, key: str):
        # Une page restée ouverte peut viser le même horodatage après un remplacement.
        expected = request.headers.get("X-BST-Profile")
        if expected is not None and expected != request.state.player_scope.tag:
            raise HTTPException(409, "Profil modifié. Recharge la page.", headers=PRIVATE)
        session = _read(request, keys=[key])["details"][0]
        return JSONResponse(_sharing(session), headers=PRIVATE)

    return router
