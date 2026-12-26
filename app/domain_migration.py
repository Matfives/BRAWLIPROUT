"""Redirections interdomaines facultatives, sans accès à SQLite ni à Supercell."""

import os
import re
from datetime import date, datetime, timezone
from urllib.parse import parse_qsl, urlencode

from fastapi import Request
from fastapi.responses import RedirectResponse

from app.battle_types import TROPHY_MODES
from app.brand import DOMAIN, LEGACY_DOMAIN, Brand
from app.presentation import BRAWLER_SORT_OPTIONS
from app.ranked_stats import COMPARISON_SORTS
from app.seo import PUBLIC_PAGES
from app.trophy_map_stats import SURVIVOR_FORMATS
from app.weekly import KINDS, monday

SOURCES = {LEGACY_DOMAIN, "www." + LEGACY_DOMAIN, "www." + DOMAIN}
TAG = re.compile(r"[a-zA-Z0-9]{2,15}")
PLAYER = re.compile(r"/joueurs/([a-zA-Z0-9]{2,15})(/.*)?")
PERIOD = {"7", "30", "all"}


def _week(value: str) -> bool:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return False
    return day.isoformat() == value and day.weekday() == 0 and day.year >= 2017 and day <= monday(datetime.now(timezone.utc))


def _player_fields(suffix: str) -> dict | None:
    if suffix in ("", "/modes"):
        return {}
    if suffix == "/trophees":
        return {"period": PERIOD, "series": {"account", "prestige"}}
    if suffix == "/ranked":
        return {"period": PERIOD, "mode": TROPHY_MODES, "comparison_sort": COMPARISON_SORTS,
                "page": re.compile(r"[1-9][0-9]{0,4}"), "brawler": re.compile(r"[0-9]{1,9}")}
    if suffix == "/cartes" or (suffix.startswith("/modes/") and suffix[7:] in TROPHY_MODES):
        return {"period": PERIOD, "mode": TROPHY_MODES, "format": SURVIVOR_FORMATS,
                "brawler": re.compile(r"[0-9]{1,9}")}
    if re.fullmatch(r"/brawlers(?:/[0-9]{1,9})?", suffix):
        return {"sort": BRAWLER_SORT_OPTIONS, "period": PERIOD}
    return None


def _destination(path: str, query: bytes) -> str | None:
    # Ne jamais concaténer une URI brute. Les filtres libres restent sur leur origine.
    if len(query) > 512:
        return None
    try:
        pairs = parse_qsl(query.decode("ascii"), strict_parsing=True, errors="strict", max_num_fields=8)
    except ValueError:
        return None
    params = dict(pairs)
    if len(params) != len(pairs):
        return None
    if path == "/recaps":
        if not params.keys() <= {"tag", "type_bilan", "semaine"}:
            return None
        if params.get("type_bilan", "trophees") not in KINDS:
            return None
        if "semaine" in params and not _week(params["semaine"]):
            return None
        if "tag" in params:
            tag = params["tag"].removeprefix("#")
            if not TAG.fullmatch(tag):
                return None
            params["tag"] = tag.upper()
    elif path in ("/joueurs", "/clubs") and "tag" in params:
        tag = params.pop("tag").removeprefix("#")
        if not TAG.fullmatch(tag) or (path == "/joueurs" and params):
            return None
        if params.keys() - {"days"} or params.get("days", "7") not in {"1", "7", "30"}:
            return None
        path += "/" + tag.upper()
    elif path.startswith("/clubs/"):
        code = path[7:]
        if not TAG.fullmatch(code) or params.keys() - {"days"} or params.get("days", "7") not in {"1", "7", "30"}:
            return None
        path = "/clubs/" + code.upper()
    elif match := PLAYER.fullmatch(path):
        suffix = match[2] or ""
        fields = _player_fields(suffix)
        if fields is None or params.keys() - fields.keys():
            return None
        for key, value in pairs:
            choices = fields[key]
            if isinstance(choices, re.Pattern):
                if not choices.fullmatch(value):
                    return None
            elif value not in choices:
                return None
        path = "/joueurs/" + match[1].upper() + suffix
    elif path not in PUBLIC_PAGES or params:
        return None
    return path + ("?" + urlencode(params) if params else "")


def public_redirect(request: Request, brand: Brand) -> RedirectResponse | None:
    if (os.getenv("BRAWL_PUBLIC_REDIRECTS") != "1" or brand.hostname != DOMAIN
            or request.method not in ("GET", "HEAD") or request.scope["scheme"] != "https"
            or request.headers.get("host", "").lower().removesuffix(":443") not in SOURCES
            or "authorization" in request.headers
            or any(name.removeprefix("__Host-").startswith("brawliprout_") for name in request.cookies)):
        return None
    path = request.scope["path"]
    if request.scope.get("raw_path", path.encode()) != path.encode():
        return None
    target = _destination(path, request.scope["query_string"])
    if target is None:
        return None
    return RedirectResponse(brand.url + target, status_code=301, headers={
        "Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
        "Vary": "Cookie, Authorization",
    })
