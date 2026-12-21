"""Une configuration persistante par administrateur, une source OBS en lecture seule."""
import asyncio
import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import closing

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.account_pages import current_session, read_account_form, require_csrf
from app.config import ConfigurationError, normalize_tag
from app.game_images import cached_icon, rank_info
from app.presentation import integer_or_none, prestige_level_total, text_or
from app.sqlite_backup import STREAM_SCHEMA, open_read_only

HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
           "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff"}
OUTCOMES = ["wins", "losses", "rate", "streak"]
MODELS = {
    "trophies": ["player", "trophies", "gain", *OUTCOMES, "games", "prestige", "prestigeGain"],
    "ranked": ["rank", "elo", "eloGain", *OUTCOMES],
    "goal": ["goal"],
}
MODELS["mixed"] = list(dict.fromkeys(field for fields in MODELS.values() for field in fields))
OPTIONS = {
    "model": MODELS, "layout": ("banner", "card", "panel", "minimal"),
    "motion": ("off", "light", "dynamic"), "align": ("start", "center", "end"),
    "bar": ("dynamic", "gold", "neon", "rainbow", "custom"),
    "metric": ("trophies", "elo", "prestige", "wins"), "hours": ("2", "4", "6", "8"),
}
LIMITS = {"size": (50, 180), "font": (14, 32), "gap": (4, 24), "radius": (0, 40),
          "border": (0, 5), "opacity": (0, 100), "start": (0, 999999999), "target": (1, 999999999)}


def checked_config(raw):
    error = HTTPException(422, "Configuration invalide.", headers=HEADERS)
    try:
        config = json.loads(raw)
    except (ValueError, RecursionError):
        raise error from None
    if not isinstance(config, dict) or set(config) != set(OPTIONS) | set(LIMITS) | {"fields", "caption", "color", "endColor"}:
        raise error
    for key, choices in OPTIONS.items():
        if not isinstance(config[key], str) or config[key] not in choices:
            raise error
    fields = config["fields"]
    model = config["model"]
    if not isinstance(fields, list) or not fields or any(field not in MODELS[model] for field in fields):
        raise error
    if len(set(fields)) != len(fields) or (model == "mixed" and len(fields) > 6):
        raise error
    for key, (low, high) in LIMITS.items():
        value = config[key]
        if value is None and key in ("start", "target") and "goal" not in fields:
            continue
        if type(value) is not int or not low <= value <= high:
            raise error
    for key in ("color", "endColor"):
        if not isinstance(config[key], str) or not re.fullmatch("#[0-9a-fA-F]{6}", config[key]):
            raise error
    if not isinstance(config["caption"], str) or len(config["caption"]) > 42 or re.search(r"[\x00-\x1f\ud800-\udfff]", config["caption"]):
        raise error
    if "goal" in fields and config["target"] <= config["start"]:
        raise error
    return config


def streamer_profile(request, tag):
    snapshot = request.app.state.collector.latest(tag) if tag else None
    raw = snapshot.profile if snapshot and snapshot.profile else {}
    rank = text_or(raw.get("rankedRankName"), "")
    level = integer_or_none(raw.get("rankedRank"))
    if not rank and level is not None and level >= 0:
        rank = f"Rang {level}"
    label, emblem = rank_info(rank)
    return {
        "tag": tag, "name": text_or(raw.get("name"), ""),
        "avatar": cached_icon(request, tag) if tag else "",
        "trophies": integer_or_none(raw.get("trophies")),
        "prestige": prestige_level_total(raw),
        "rank": label, "emblem": emblem, "elo": integer_or_none(raw.get("rankedElo")),
        "observed": snapshot.fetched_at if raw else None,
    }


def player_tag(value):
    try:
        if len(value) <= 32:
            return normalize_tag(value)
    except ConfigurationError:
        pass
    raise HTTPException(422, "Tag joueur invalide.", headers=HEADERS)


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def read_overlay(path, *, account=None, token=None):
    if not path.is_file():
        return None
    with closing(open_read_only(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='stream_overlays'").fetchone():
            return None
        query = """SELECT player_tag, config_json, token_hash IS NOT NULL
                   FROM stream_overlays JOIN brawliprout_admins USING(account_id) WHERE """
        if token is not None:
            return db.execute(query + "token_hash=?", (digest(token),)).fetchone()
        return db.execute(query + "account_id=?", (account,)).fetchone()


def update_overlay(path, session, action, tag, config):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        account = session.account.id
        if not db.execute("SELECT 1 FROM brawliprout_admins WHERE account_id=?", (account,)).fetchone():
            raise HTTPException(403, headers=HEADERS)
        db.execute(STREAM_SCHEMA.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1))
        if action == "revoke":
            db.execute("UPDATE stream_overlays SET token_hash=NULL WHERE account_id=?", (account,))
            return None
        db.execute("""INSERT INTO stream_overlays(account_id,player_tag,config_json) VALUES(?,?,?)
                      ON CONFLICT(account_id) DO UPDATE SET player_tag=excluded.player_tag,
                      config_json=excluded.config_json""", (account, tag, json.dumps(config)))
        if action == "issue":
            token = secrets.token_urlsafe(32)
            db.execute("UPDATE stream_overlays SET token_hash=? WHERE account_id=?", (digest(token), account))
            return token
    return None


async def storage(function, *args, **kwargs):
    try:
        return await asyncio.to_thread(function, *args, **kwargs)
    except sqlite3.Error:
        raise HTTPException(503, "Configuration temporairement indisponible.", headers=HEADERS) from None


def studio_router(templates, headers):
    router = APIRouter(prefix="/streaming")

    @router.get("")
    async def streaming_studio(request: Request, tag: str = ""):
        session = current_session(request)
        row = await storage(read_overlay, request.app.state.collector.archive_path, account=session.account.id)
        selected = player_tag(tag) if tag else row[0] if row else session.account.primary_tag
        profile = streamer_profile(request, selected or "")
        return templates.TemplateResponse(
            request=request, name="streaming/studio.html", headers=headers,
            context={"streamer": profile, "display_profile": {k: v for k, v in profile.items() if k != "observed"},
                     "settings": checked_config(row[1]) if row else {}, "active": bool(row and row[2]),
                     "csrf_token": session.csrf_token, "models": MODELS},
        )

    @router.post("")
    async def configure(request: Request):
        session = current_session(request)
        fields = await read_account_form(request)
        require_csrf(fields, session.csrf_token)
        action = fields.get("action")
        if action not in ("apply", "issue", "revoke"):
            raise HTTPException(422, headers=headers)
        tag = config = None
        if action != "revoke":
            tag = player_tag(fields.get("tag", ""))
            config = checked_config(fields.get("config", ""))
        token = await storage(update_overlay, request.app.state.collector.archive_path, session, action, tag, config)
        return JSONResponse({"token": token}, headers=headers)

    return router


def broadcast_router(templates):
    router = APIRouter(prefix="/overlay")

    @router.get("")
    async def overlay():
        # Coquille indépendante des sessions, des menus et de la mesure d’audience.
        html = templates.env.get_template("streaming/overlay.html").render()
        return HTMLResponse(html, headers={**HEADERS, "Content-Security-Policy":
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' https://cdn.brawlify.com; connect-src 'self'; base-uri 'none'; form-action 'none'"})

    @router.get("/state")
    async def overlay_state(request: Request):
        match = re.fullmatch(r"Bearer ([a-zA-Z0-9_-]{43})", request.headers.get("authorization", ""))
        if not match:
            return JSONResponse({}, status_code=404, headers=HEADERS)
        row = await storage(read_overlay, request.app.state.collector.archive_path, token=match[1])
        if not row:
            return JSONResponse({}, status_code=404, headers=HEADERS)
        config = checked_config(row[1])
        fields = set(config["fields"])
        if "goal" in fields:
            fields.add(config["metric"])
        if "player" in fields:
            fields.update(("avatar", "name"))
        if "rank" in fields:
            fields.add("emblem")
        profile = streamer_profile(request, row[0])
        public = {key: value for key, value in profile.items() if key in fields}
        config.pop("hours")
        if "goal" not in fields:
            for key in ("caption", "metric", "start", "target", "bar", "endColor"):
                config.pop(key)
        return JSONResponse({"config": config, "profile": public}, headers=HEADERS)

    return router
