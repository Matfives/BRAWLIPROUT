"""Administration réservée aux administrateurs autorisés."""

import asyncio
import shutil
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import esport_admin, esport_beta, retention, stream_admin
from app.esport import ROLES
from app.analytics import analytics_enabled

from app.account_pages import current_session, read_account_form, require_csrf
from app.club_stats import club_admin
from app.admin_access import is_admin
from app.admin_stats import database_sizes, read_accounts, read_data, read_overview
from app.accounts import scheduled_player_tags
from app.config import ConfigurationError, load_player_tag
from app.presentation import PARIS, present_mode
from app.streaming import studio_router

PRIVATE_HEADERS = {'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow', 'Referrer-Policy': 'no-referrer'}
SECTIONS = (
    ('', 'Vue d’ensemble'), ('utilisateurs', 'Utilisateurs'), ('esport', 'Esport'), ('tracking', 'Tracking et collecteur'),
    ('api', 'API Supercell'), ('donnees', 'Parties et données'), ('infrastructure', 'Sauvegardes et infrastructure'),
    ('retention', 'Conservation'), ('umami', 'Audience Umami'), ('streaming', 'Streaming Studio'), ('streaming/pilotage', 'Pilotage Streaming'),
)


def admin_page_context(request: Request) -> dict:
    session = current_session(request)
    return {'is_site_admin': bool(session and is_admin(
        request.app.state.collector.archive_path, session.account.id,
    ))}


def require_admin(request: Request):
    session = current_session(request)
    if session is None:
        raise HTTPException(303, headers={**PRIVATE_HEADERS, 'Location': '/connexion'})
    if not is_admin(request.app.state.collector.archive_path, session.account.id):
        raise HTTPException(403, 'Accès réservé à l’administrateur.', headers=PRIVATE_HEADERS)


async def _read_stats(function, *args):
    try:
        return await asyncio.to_thread(function, *args)
    except (sqlite3.Error, OSError):
        raise HTTPException(503, 'Statistiques momentanément indisponibles.', headers=PRIVATE_HEADERS) from None


def _infrastructure(path):
    sizes = database_sizes(path)
    try:
        disk = shutil.disk_usage(path.parent).free
    except OSError:
        disk = None
    return {'sizes': sizes, 'free_bytes': disk}


def _process_peak_memory():
    # Sous Linux, ru_maxrss représente le pic de mémoire résidente en Kio.
    import sys
    if sys.platform != 'linux':
        return None
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def _scheduled_tags(tags):
    try:
        legacy = load_player_tag()
    except ConfigurationError:
        legacy = None
    scheduled = scheduled_player_tags(tags, legacy)
    return (legacy if legacy in scheduled else None), scheduled


def _tracked_state(collector, tags, now):
    legacy, scheduled = _scheduled_tags(tags)
    threshold = 2 * collector.metrics.interval if collector.metrics.interval else None
    failed = stale = unknown = 0
    for tag in scheduled:
        result = collector.latest(tag)
        if result is None:
            unknown += 1
        elif not result.complete:
            failed += 1
        elif threshold is not None and result.fetched_at is not None:
            stale += (now - result.fetched_at).total_seconds() > threshold
        else:
            unknown += 1
    return {'legacy': legacy, 'scheduled': len(scheduled), 'failed': failed,
            'stale': stale if threshold is not None else None, 'unknown': unknown}


def admin_router(templates) -> APIRouter:
    router = APIRouter(prefix='/admin', dependencies=[Depends(require_admin)])
    router.include_router(studio_router(templates, PRIVATE_HEADERS))
    templates.env.filters.update(
        game_mode_name=present_mode,
        iso_timestamp=lambda stamp: _timestamp(stamp).isoformat(),
        local_timestamp=lambda stamp: _timestamp(stamp).astimezone(PARIS).strftime('%d/%m/%Y à %H:%M'),
    )

    def render(request, section, **data):
        return templates.TemplateResponse(
            request=request, name='admin.html', headers=PRIVATE_HEADERS,
            context={'section': section, 'sections': SECTIONS, **data},
        )

    @router.get('', response_class=HTMLResponse)
    async def admin_dashboard(request: Request):
        collector = request.app.state.collector
        now = datetime.now(timezone.utc)
        overview = await _read_stats(read_overview, collector.archive_path, now)
        sizes = await asyncio.to_thread(database_sizes, collector.archive_path)
        _, scheduled = _scheduled_tags(overview['tags'])
        return render(request, '', **overview, sizes=sizes, scheduled=len(scheduled), metrics=collector.metrics)

    @router.api_route('/utilisateurs', methods=['GET', 'POST'], response_class=HTMLResponse)
    async def admin_accounts(request: Request, page: int = Query(1, ge=1, le=1000000)):
        query, verification, tracking, order = '', 'all', 'all', 'registered'
        if request.method == 'POST':
            fields = await read_account_form(request)
            require_csrf(fields, current_session(request).csrf_token)
            query = fields.get('query', '').strip()
            verification = fields.get('verification', 'all')
            tracking = fields.get('tracking', 'all')
            order = fields.get('order', 'registered')
            raw_page = fields.get('page', '1')
            if (len(query) > 254 or verification not in ('all', 'yes', 'no') or tracking not in ('all', 'yes', 'no')
                or order not in ('registered', 'activity') or not raw_page.isascii() or not raw_page.isdecimal()
                or len(raw_page) > 7 or not 1 <= int(raw_page) <= 1000000):
                raise HTTPException(422, 'Filtres invalides.', headers=PRIVATE_HEADERS)
            page = int(raw_page)
        path = request.app.state.collector.archive_path
        data = await _read_stats(read_accounts, path, query, verification, tracking, order, page, datetime.now(timezone.utc))
        return render(request, 'utilisateurs', **data, query=query, verification=verification, tracking=tracking, order=order)

    @router.api_route("/streaming/pilotage", methods=["GET", "POST"])
    async def streaming_admin(request: Request):
        session = current_session(request)
        collector = request.app.state.collector
        engine = collector.streaming
        if request.method == "POST":
            fields = await read_account_form(request)
            require_csrf(fields, session.csrf_token)
            if "mode" in fields and "action" not in fields:
                fields["action"] = "settings"
            async with engine.lock:
                await _read_stats(stream_admin.apply, engine.path, session, fields, int(engine.clock()))
                await engine.reload()
                engine.wake.set()
            return RedirectResponse("/admin/streaming/pilotage", status_code=303, headers=PRIVATE_HEADERS)
        data = await _read_stats(stream_admin.dashboard, engine.path, int(engine.clock()))
        for live in data["lives"]:
            tag = live["tag"]
            live["due"] = int(max(engine.due.get(tag, 0), engine.clock()+collector.cooldown))
            live["error"] = engine.errors.get(tag) or live["error"]
        metrics = [r for r in collector.metrics.api_summary(24) if r["origin"] == "streaming"]
        return templates.TemplateResponse(
            request=request, name="streaming/admin.html", headers=PRIVATE_HEADERS,
            context=dict(data, csrf=session.csrf_token, calls=sum(r["total"] for r in metrics),
                         limited=sum(r["limited"] for r in metrics), pause=int(collector.cooldown+.99)),
        )

    @router.api_route("/esport", methods=["GET", "POST"], response_class=HTMLResponse)
    async def admin_esport(request: Request, page: int = Query(1, ge=1, le=1000000)):
        session = current_session(request)
        fields = {"page": str(page)}
        if request.method == "POST":
            fields = await read_account_form(request)
            require_csrf(fields, session.csrf_token)
            if fields.keys() - {"csrf_token", "page", "query", "state", "visibility"}:
                raise HTTPException(422, "Filtres invalides.", headers=PRIVATE_HEADERS)
        data = await _read_stats(esport_admin.overview, request.app.state.collector, session, fields)
        return render(request, "esport", **data)

    @router.post("/esport/{org_id}/suivi")
    async def admin_esport_tracking(request: Request, org_id: int):
        if not 0 < org_id < 2**63:
            raise HTTPException(404, "Organisation introuvable.", headers=PRIVATE_HEADERS)
        session = current_session(request)
        fields = await read_account_form(request)
        require_csrf(fields, session.csrf_token)
        await _read_stats(esport_beta.decide, request.app.state.collector, session, org_id, fields)
        return RedirectResponse(f"/admin/esport/{org_id}", status_code=303, headers=PRIVATE_HEADERS)

    @router.get("/esport/{org_id}", response_class=HTMLResponse)
    async def admin_esport_detail(request: Request, org_id: int):
        if not 0 < org_id < 2**63:
            raise HTTPException(404, "Organisation introuvable.", headers=PRIVATE_HEADERS)
        data = await _read_stats(esport_admin.inspect, request.app.state.collector, current_session(request), org_id)
        return render(request, "esport", roles=ROLES, **data)

    @router.get('/{section}', response_class=HTMLResponse)
    async def admin_section(request: Request, section: str, days: int = Query(7)):
        if section not in {'tracking', 'api', 'donnees', 'infrastructure', 'umami', 'retention'}:
            raise HTTPException(404, 'Section introuvable.', headers=PRIVATE_HEADERS)
        if days not in (1, 7, 30):
            raise HTTPException(422, 'Période invalide.', headers=PRIVATE_HEADERS)
        collector = request.app.state.collector
        now = datetime.now(timezone.utc)
        if section == 'tracking':
            data = await _read_stats(read_overview, collector.archive_path, now)
            data['club_counts'] = await asyncio.to_thread(club_admin, collector.archive_path)
            from app.map_center import monitoring
            data['rotations'] = await asyncio.to_thread(monitoring, collector)
            data['club_service'] = collector.clubs
            data.update(_tracked_state(collector, data['tags'], now))
        elif section == 'donnees':
            data = await _read_stats(read_data, collector.archive_path, now, days)
            data['sizes'] = await asyncio.to_thread(database_sizes, collector.archive_path)
        elif section == 'retention':
            info = await _read_stats(retention.report, collector.archive_path, int(now.timestamp()))
            data = {'retention': info, 'batch': retention.BATCH}
        elif section == 'api':
            data = {'api_rows': collector.metrics.api_summary(days * 24)}
        elif section == 'infrastructure':
            data = await asyncio.to_thread(_infrastructure, collector.archive_path)
            data['peak_memory'] = _process_peak_memory()
        else:
            data = {'audience_enabled': analytics_enabled()}
        return render(request, section, **data, metrics=collector.metrics, now=now, days=days)

    return router


def _timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc) if isinstance(value, int) else value
