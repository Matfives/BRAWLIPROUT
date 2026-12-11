"""Tableau de bord privé, en lecture seule."""

import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from app.account_pages import current_session
from app.admin_access import is_admin

PRIVATE_HEADERS = {'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow'}
PAGE_SIZE = 50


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


def read_overview(path: Path, page: int) -> dict:
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        count = lambda sql: db.execute(sql).fetchone()[0]
        total = count('SELECT COUNT(*) FROM brawliprout_accounts')
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages)
        return {
            'account_count': total,
            'tracked_count': count('SELECT COUNT(DISTINCT primary_tag) FROM brawliprout_accounts'),
            'favorite_count': count('SELECT COUNT(*) FROM brawliprout_favorites') if 'brawliprout_favorites' in tables else 0,
            'battle_count': count('SELECT COUNT(*) FROM battles') if 'battles' in tables else 0,
            'archived_player_count': count('SELECT COUNT(DISTINCT player_tag) FROM battles') if 'battles' in tables else 0,
            'accounts': [dict(row) for row in db.execute(
                'SELECT id, username, primary_tag FROM brawliprout_accounts ORDER BY id LIMIT ? OFFSET ?',
                (PAGE_SIZE, (page - 1) * PAGE_SIZE),
            )],
            'page': page, 'pages': pages,
        }


def admin_router(templates) -> APIRouter:
    router = APIRouter(prefix='/admin', dependencies=[Depends(require_admin)])

    @router.get('', response_class=HTMLResponse)
    async def admin_dashboard(request: Request, page: int = Query(1, ge=1, le=1000000)):
        collector = request.app.state.collector
        try:
            overview = await asyncio.to_thread(read_overview, collector.archive_path, page)
        except sqlite3.Error:
            raise HTTPException(503, 'Statistiques momentanément indisponibles.', headers=PRIVATE_HEADERS) from None
        for account in overview['accounts']:
            tag = account['primary_tag']
            result = collector.latest(tag) if tag else None
            account['collected_at'] = result.fetched_at if result else None
            account['collection_status'] = (
                'Aucun profil principal' if not tag else
                'En cours' if collector.is_collecting(tag) else
                'Pas encore observée depuis le redémarrage' if result is None else
                'Erreur ou collecte partielle' if any((result.profile_error, result.battles_error,
                                                       result.archive_error, result.trophy_error)) else
                'Réussie'
            )
        return templates.TemplateResponse(request=request, name='admin.html', context=overview, headers=PRIVATE_HEADERS)

    return router
