"""Résolution du joueur pour les pages publiques, du compte et de l’espace local."""

import asyncio
from dataclasses import dataclass
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Request
from jinja2 import pass_context

from app.account_pages import NO_STORE, current_session, require_csrf
from app.config import ConfigurationError, load_player_tag, local_dashboard_enabled, normalize_tag, withdrawn


@dataclass(frozen=True)
class PlayerScope:
    tag: str | None
    account_id: int | None = None
    config_error: str | None = None
    is_public: bool = False


def account_player(request: Request) -> PlayerScope | None:
    session = current_session(request)
    if session is None:
        return None
    return PlayerScope(session.account.primary_tag, session.account.id)


async def require_account_scope(request: Request) -> None:
    scope = await asyncio.to_thread(account_player, request)
    if scope is None:
        login = request.url_for("account_login").path + "?retour=profil"
        raise HTTPException(303, headers={**NO_STORE, "Location": login})
    if withdrawn(scope.tag):
        raise HTTPException(404, "Profil indisponible.", headers=NO_STORE)
    request.state.player_scope = scope


async def require_primary_scope(request: Request, _: None = Depends(require_account_scope)) -> None:
    if request.state.player_scope.tag is None:
        raise HTTPException(303, headers={**NO_STORE, "Location": request.url_for("dashboard").path})


def require_local_scope(request: Request) -> None:
    if not local_dashboard_enabled():
        raise HTTPException(404, "Page introuvable.", headers=NO_STORE)
    try:
        tag = load_player_tag()
        if withdrawn(tag):
            raise HTTPException(404, "Profil indisponible.", headers=NO_STORE)
        request.state.player_scope = PlayerScope(tag)
    except ConfigurationError as error:
        request.state.player_scope = PlayerScope(None, config_error=str(error))


def canonical_player_path(request: Request, tag: str) -> str:
    params = dict(request.path_params, tag=tag[1:])
    path = request.url_for(request.scope["route"].name, **params).path
    query = urlencode(request.query_params.multi_items())
    return f"{path}?{query}" if query else path


def require_public_stats_scope(request: Request, tag: str) -> None:
    try:
        normalized = normalize_tag(tag)
    except ConfigurationError:
        raise HTTPException(400, "Tag du joueur invalide.", headers=NO_STORE) from None
    if normalized[1:] != tag:
        raise HTTPException(303, headers={**NO_STORE, "Location": canonical_player_path(request, normalized)})
    request.state.player_scope = PlayerScope(normalized, is_public=True)


def player_path(request: Request, endpoint: str, **params) -> str:
    scope = getattr(request.state, "player_scope", None)
    if scope is not None and scope.is_public:
        return request.url_for(f"public_{endpoint}", tag=scope.tag[1:], **params).path
    name = f"local_{endpoint}" if scope is not None and scope.account_id is None else endpoint
    return request.url_for(name, **params).path


@pass_context
def player_url(context, endpoint: str, **params) -> str:
    return player_path(context["request"], endpoint, **params)


def player_page_context(request: Request) -> dict:
    session = current_session(request)
    scope = getattr(request.state, "player_scope", None)
    return {
        "signed_in_account": session.account.visible() if session else None,
        "session_csrf_token": session.csrf_token if session else None,
        "player_scope": scope,
        "public_stats_tag": scope.tag if scope is not None and scope.is_public else None,
    }


def require_current_player_form(request: Request, fields: dict[str, str]) -> None:
    require_csrf(fields, current_session(request).csrf_token)
    if fields.get("player_tag") != request.state.player_scope.tag:
        raise HTTPException(409, "Ton profil principal a changé. Recharge la page et réessaie.", headers=NO_STORE)
