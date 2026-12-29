"""Mesure d’audience facultative, sans identifiant de compte ni tag de joueur."""

import os
import re
from uuid import UUID

from fastapi import Request

from app.account_pages import current_session
from app.config import ConfigurationError, _read_local_env

PRIVATE_ROUTES = (
    '/esport', '/overlay', '/streaming', '/admin', '/local', '/connexion', '/deconnexion', '/inscription', '/mot-de-passe-oublie',
    '/mentions-legales', '/confidentialite', '/parametres', '/tableau-de-bord', '/objectifs',
)


def analytics_enabled() -> bool:
    # Les anciens identifiants seuls ne doivent jamais réactiver le traceur.
    return os.environ.get("BRAWL_UMAMI_ENABLED") == "1"


def analytics_context(request: Request) -> dict:
    if not analytics_enabled():
        return {"umami": None}
    route = getattr(request.scope.get('route'), 'path', '')
    if request.method != 'GET' or not route or route.startswith(PRIVATE_ROUTES) or current_session(request) is not None:
        return {'umami': None}
    try:
        local = _read_local_env()
    except ConfigurationError:
        local = {}
    website = os.environ.get('BRAWL_UMAMI_WEBSITE_ID', local.get('BRAWL_UMAMI_WEBSITE_ID')) or ''
    domains = os.environ.get('BRAWL_UMAMI_DOMAINS', local.get('BRAWL_UMAMI_DOMAINS')) or ''
    allowed = {domain.strip().lower() for domain in domains.split(',') if domain.strip()}
    if request.url.hostname not in allowed:
        return {'umami': None}
    try:
        website = str(UUID(website))
    except (ValueError, AttributeError):
        return {'umami': None}
    # Le patron de route contient {tag}/{brawler_id}, jamais leurs valeurs ni la query string.
    safe_path = re.sub(r'\{[^}]+\}', 'detail', route)
    return {'umami': {'website': website, 'path': safe_path, 'domains': ','.join(sorted(allowed))}}
