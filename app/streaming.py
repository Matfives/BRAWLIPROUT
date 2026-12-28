"""Une configuration persistante par compte, une source OBS en lecture seule."""
import asyncio
import hashlib
import json
import re
import secrets
import sqlite3
import time
from collections import Counter
from contextlib import closing
from time import monotonic

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.account_pages import current_session, read_account_form, require_csrf
from app.config import ConfigurationError, normalize_tag
from app.game_images import cached_icon
from app import stream_engine, stream_policy as policy
from app.stream_stats import display, measures
from app.sqlite_backup import STREAM_SCHEMA, open_read_only

HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
           "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff"}
OUTCOMES = ["wins", "losses", "rate", "streak"]
MODELS = {
    "trophies": ["player", "trophies", "gain", *OUTCOMES, "games", "prestige", "prestigeGain"],
    "ranked": ["rank", "elo", "eloGain", *OUTCOMES, "games"],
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
    profile = measures(raw)
    if tag:
        profile["avatar"] = cached_icon(request, tag)
    return dict(profile, tag=tag, observed=snapshot.fetched_at if raw else None)


def player_tag(value):
    try:
        if len(value) <= 32:
            return normalize_tag(value)
    except ConfigurationError:
        pass
    raise HTTPException(422, "Tag joueur invalide.", headers=HEADERS)


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def read_overlay(path, *, session=None, token=None):
    if not path.is_file():
        return None
    with closing(open_read_only(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='stream_overlays'").fetchone():
            return None
        query = """SELECT player_tag, config_json, token_hash IS NOT NULL, account_id
                   FROM stream_overlays WHERE """
        if token is not None:
            db.execute("BEGIN")
            row = db.execute(query + "token_hash=?", (digest(token),)).fetchone()
            if not row or policy.access(db, row[3], row[0])["reason"]:
                return None
            state = None
            if stream_engine.installed(db):
                recent = db.execute("""SELECT player_tag,state_json FROM stream_sessions
                                       WHERE account_id=? ORDER BY id DESC LIMIT 1""", (row[3],)).fetchone()
                if recent and recent[0] == row[0]:
                    state = json.loads(recent[1])
            return (*row[:3], state)
        db.execute("BEGIN")
        verify_actor(db, session)
        rights = policy.access(db, session.account.id)
        if rights["reason"]:
            raise HTTPException(403, rights["reason"], headers=HEADERS)
        row = db.execute(query + "account_id=?", (session.account.id,)).fetchone()
        return row if row and not policy.withdrawn(row[0]) else None


COMMANDS = ("start", "stop", "extend", "reset", "refresh")


def update_overlay(path, session, action, tag, config, generation="", clock=None):
    with stream_engine.transaction(path) as db:
        account = session.account.id
        verify_actor(db, session)
        rights = policy.access(db, account, tag)
        live = stream_engine.active(db, account)
        if live and policy.withdrawn(live["player_tag"]):
            live = None
        if live and tag and tag != live["player_tag"]:
            raise HTTPException(409, "Termine le live avant de changer de joueur.")
        if rights["reason"]:
            raise HTTPException(403, rights["reason"], headers=HEADERS)
        policy.migrate(db)
        db.execute(STREAM_SCHEMA.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1))
        if action == "revoke":
            db.execute("UPDATE stream_overlays SET token_hash=NULL WHERE account_id=?", (account,))
            return None
        if action in COMMANDS:
            stream_engine.command(db, account, action, tag, config, generation, int(clock()))
            if action not in ("start", "reset"):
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


def verify_actor(db, session):
    if not db.execute("""SELECT 1 FROM brawliprout_sessions
                         WHERE account_id=? AND token_hash=? AND expires_at>?""",
                      (session.account.id, digest(session.token), int(time.time()))).fetchone():
        raise HTTPException(403, "Session expirée.", headers=HEADERS)


def permissions(path, account, tag=None):
    with closing(open_read_only(path)) as db:
        return policy.access(db, account, tag)


HISTORY_PAGE = 25


def session_view(path, session, history, tag, now, before):
    account = session.account.id
    with closing(open_read_only(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        verify_actor(db, session)
        rights = policy.access(db, account, tag)
        live = stream_engine.active(db, account)
        if live and policy.withdrawn(live["player_tag"]):
            live = None
        if live and tag and tag != live["player_tag"]:
            raise HTTPException(409, "Termine le live avant de changer de joueur.")
        if rights["reason"]:
            raise HTTPException(403, rights["reason"], headers=HEADERS)
        rows = stream_engine.read_history(db, account, HISTORY_PAGE + 1 if history else 1, before)
        if live:
            tag = live["player_tag"]
        usage = policy.quota(db, account, tag or rights["primary"], now)
        limits = policy.settings(db)
        busy = db.execute("SELECT COUNT(*) FROM stream_sessions WHERE active=1 AND expires_at>?",
                          (now,)).fetchone()[0] if stream_engine.installed(db) else 0
        limits["available"] = max(0, limits["capacity"] - busy)
        return rows, usage, limits


def studio_router(templates, headers):
    router = APIRouter(prefix="/streaming")

    @router.get("")
    async def streaming_studio(request: Request, tag: str = ""):
        session = current_session(request)
        path = request.app.state.collector.archive_path
        rights = await storage(permissions, path, session.account.id) if session else {
            "reason": "Connecte-toi pour accéder au Streaming Studio."}
        if rights["reason"]:
            return templates.TemplateResponse(request=request, name="streaming/discover.html", headers=headers,
                                              context={"rights": rights})
        row = await storage(read_overlay, path, session=session)
        selected = player_tag(tag) if tag else row[0] if row else rights["primary"]
        if not rights["admin"]:
            selected = rights["primary"]
        elif selected and (await storage(permissions, path, session.account.id, selected))["reason"]:
            if tag:
                raise HTTPException(422, "Choisis un profil déjà suivi.", headers=headers)
            selected = rights["primary"]
        recent = await storage(stream_engine.history, request.app.state.collector.archive_path, session.account.id)
        if recent and not recent[0]["reason"]:
            selected = recent[0]["player_tag"]
        profile = streamer_profile(request, selected or "")
        return templates.TemplateResponse(
            request=request, name="streaming/studio.html", headers=headers,
            context={"rights": rights, "streamer": profile, "display_profile": {k: v for k, v in profile.items() if k != "observed"},
                     "settings": checked_config(row[1]) if row else {}, "active": bool(row and row[2]),
                     "csrf_token": session.csrf_token, "models": MODELS},
        )

    @router.get("/sessions")
    async def sessions(request: Request, history: bool = False, tag: str = "", before: int | None = None):
        if before is not None and (not history or not 0 < before < 2**63):
            raise HTTPException(422, headers=headers)
        session = current_session(request)
        collector = request.app.state.collector
        engine = collector.streaming
        if not session:
            raise HTTPException(403, headers=headers)
        rows, usage, limits = await storage(session_view, collector.archive_path, session, history,
                                            player_tag(tag) if tag else None, int(engine.clock()), before)
        next_page = rows[HISTORY_PAGE - 1]["id"] if len(rows) > HISTORY_PAGE else None
        running = bool(rows and not rows[0]["reason"])
        now = engine.clock()
        live_tag = rows[0]["player_tag"] if running else None
        return JSONResponse(dict(rows=rows[:HISTORY_PAGE], before=next_page,
                                 capacity=limits["capacity"], available=limits["available"],
                                 now=int(now), pause=int(collector.cooldown + .99),
                                 quota=usage, interval=limits["interval_s"],
                                 error=engine.errors.get(live_tag),
                                 due=int(max(now + collector.cooldown, engine.due.get(live_tag, now))) if running else None),
                            headers=headers)

    @router.post("")
    async def configure(request: Request):
        session = current_session(request)
        if not session:
            raise HTTPException(403, headers=headers)
        fields = await read_account_form(request)
        require_csrf(fields, session.csrf_token)
        action = fields.get("action")
        if action not in ("apply", "issue", "revoke", *COMMANDS):
            raise HTTPException(422, headers=headers)
        tag = config = None
        if action != "revoke":
            tag = player_tag(fields.get("tag", ""))
            if action not in ("stop", "extend", "refresh"):
                config = checked_config(fields.get("config", ""))
        engine = request.app.state.collector.streaming
        generation = fields.get("generation", "")
        if action == "reset" and fields.get("confirm") != "yes":
            raise HTTPException(422, headers=headers)
        async with engine.lock:
            token = await storage(update_overlay, engine.path, session, action, tag, config, generation, engine.clock)
            if action in COMMANDS:
                await engine.reload()
                engine.wake.set()
        if action == "refresh":
            rights = await storage(permissions, engine.path, session.account.id, tag)
            if not rights["reason"]:
                await engine.tick(generation, admin=rights["admin"])
        return JSONResponse({"token": token}, headers=headers)

    return router


def broadcast_router(templates):
    router = APIRouter(prefix="/overlay")
    # Bornes par processus et fenêtre fixe. Aucune valeur de jeton en mémoire dans ces compteurs.
    hits = Counter()
    known, previous = set(), set()
    minute = -1

    @router.get("")
    async def overlay():
        # Coquille indépendante des sessions, des menus et de la mesure d’audience.
        html = templates.env.get_template("streaming/overlay.html").render()
        return HTMLResponse(html, headers={**HEADERS, "Content-Security-Policy":
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' https://cdn.brawlify.com; connect-src 'self'; base-uri 'none'; form-action 'none'"})

    @router.get("/state")
    async def overlay_state(request: Request):
        nonlocal minute, hits, known, previous
        window = int(monotonic() // 60)
        if minute != window:
            previous = known if minute == window - 1 else set()
            known, hits, minute = set(), Counter(), window
        ip = request.client.host if request.client else "local"
        match = re.fullmatch(r"Bearer ([a-zA-Z0-9_-]{43})", request.headers.get("authorization", ""))
        source = (ip, digest(match[1])) if match else None
        # Un lien déjà lu sur le même réseau reste soumis à la vérification
        # SQLite à chaque lecture, même si d'autres clients épuisent les essais.
        counts, valid = hits, known
        if (counts["all"] >= 12000 or counts["ip", ip] >= 2400
                or counts["source", source] >= 120
                or (source not in valid and source not in previous
                    and counts["bad", ip] + counts["pending", ip] >= 30)):
            return JSONResponse({}, status_code=429, headers=HEADERS)
        counts["all"] += 1
        counts["ip", ip] += 1
        if not match:
            counts["bad", ip] += 1
            return JSONResponse({}, status_code=404, headers=HEADERS)
        counts["source", source] += 1
        checking = int(source not in valid and source not in previous)
        counts["pending", ip] += checking
        try:
            row = await storage(read_overlay, request.app.state.collector.archive_path, token=match[1])
        finally:
            counts["pending", ip] -= checking
        if not row:
            valid.discard(source)
            previous.discard(source)
            counts["bad", ip] += 1
            return JSONResponse({}, status_code=404, headers=HEADERS)
        valid.add(source)
        config = checked_config(row[1])
        fields = set(config["fields"])
        if "goal" in fields:
            fields.add(config["metric"])
        if "player" in fields:
            fields.update(("avatar", "name"))
        if "rank" in fields:
            fields.add("emblem")
        state = row[3]
        profile = display(state, config["model"]) if state else streamer_profile(request, row[0])
        events = [event for event in state.get("events", [])
                  if event["mode"] == config["model"] and event["field"] in config["fields"]] if state else []
        public = {key: value for key, value in profile.items() if key in fields}
        config.pop("hours")
        if "goal" not in fields:
            for key in ("caption", "metric", "start", "target", "bar", "endColor"):
                config.pop(key)
        payload = dict(config=config, profile=public)
        if state:
            payload.update(generation=digest(state["generation"])[:24], seq=state["seq"], events=events)
        return JSONResponse(payload, headers=HEADERS)

    return router
