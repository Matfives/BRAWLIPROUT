"""Suivi des clubs à partir des seules compositions publiques observées."""

import asyncio
import json
import logging
import os
import sqlite3
from collections import OrderedDict, deque
from contextlib import closing
from datetime import datetime, timezone
from functools import partial
from time import monotonic, time

from app.accounts import _digest
from app.brawl_api import BrawlAPIError, BrawlClient
from app.config import withdrawn, ConfigurationError, Settings, normalize_tag, _read_local_env
from app.sqlite_backup import CLUB_SCHEMA, open_read_only


def option(key, default, minimum=1):
    try:
        name = "BRAWL_CLUB_" + key
        raw = os.getenv(name)
        if raw is None:
            raw = _read_local_env().get(name, default)
        return min(100000, max(minimum, int(raw)))
    except (TypeError, ValueError):
        return default


def utcnow():
    return datetime.now(timezone.utc)


def validate_club(data, tag):
    members = data.get("members")
    invalid = BrawlAPIError("Composition du club incomplète. Réessaie plus tard.")
    if (data.get("tag") != tag or not isinstance(data.get("name"), str) or not data["name"].strip()
            or not isinstance(members, list) or len(members) > 30
            or data.get("memberCount", len(members)) != len(members)
            or type(data.get("trophies")) is not int or data["trophies"] < 0):
        raise invalid
    seen = set()
    for member in members:
        if not isinstance(member, dict) or not all(isinstance(member.get(k), str) and member[k].strip()
                                                  for k in ("name", "role", "tag")):
            raise invalid
        try:
            key = normalize_tag(member["tag"])
        except ConfigurationError:
            raise invalid from None
        if key in seen or key != member["tag"] or type(member.get("trophies")) is not int or member["trophies"] < 0:
            raise invalid
        seen.add(key)
    if not members and data["trophies"]:
        raise invalid
    # Ne conserver que les champs utilisés par le tableau de bord.
    public = {key: data[key] for key in ("tag", "name", "trophies")}
    for key in ("description", "type"):
        if isinstance(data.get(key), str):
            public[key] = data[key]
    for key in ("badgeId", "requiredTrophies"):
        if type(data.get(key)) is int:
            public[key] = data[key]
    public["members"] = [{k: m[k] for k in ("tag", "name", "role", "trophies")} for m in members]
    return public


def preferences(path, account=None):
    if not path.is_file():
        return {}
    with closing(open_read_only(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='club_preferences'").fetchone():
            return {}
        if account is None:
            return dict(db.execute("SELECT DISTINCT tag, 1 FROM club_preferences WHERE tracking=1"))
        return {tag: dict(name=name, favorite=fav, tracking=active) for tag, name, fav, active in db.execute(
            "SELECT tag,name,favorite,tracking FROM club_preferences WHERE account_id=? ORDER BY name", (account,)
        )}


def snapshot(db, data, stamp):
    db.execute("INSERT OR IGNORE INTO club_snapshots VALUES(?,?,?)",
               (data["tag"], stamp.isoformat(), json.dumps(data, ensure_ascii=False)))


def change(path, token, tag, action, observation=None):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        user = db.execute("SELECT account_id FROM brawliprout_sessions WHERE token_hash=? AND expires_at>?",
                          (_digest(token), int(time()))).fetchone()
        if not user:
            raise ValueError("Session expirée.")
        for sql in CLUB_SCHEMA.values():
            db.execute(sql.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1))
        key = (user[0], tag)
        row = db.execute("SELECT name,favorite,tracking FROM club_preferences WHERE account_id=? AND tag=?", key).fetchone()
        name, favorite, active = row or (tag, 0, 0)
        if observation:
            name = observation[0]["name"]
        if action in ("follow", "favorite"):
            column = "tracking" if action == "follow" else "favorite"
            limit = option("USER_LIMIT", 3) if column == "tracking" else 30
            count = db.execute(f"SELECT count(*) FROM club_preferences WHERE account_id=? AND {column}=1", user).fetchone()[0]
            if count >= limit and not (active if column == "tracking" else favorite):
                raise ValueError("Limite personnelle atteinte.")
        if action == "follow" and not active:
            tags = {r[0] for r in db.execute("SELECT DISTINCT tag FROM club_preferences WHERE tracking=1")}
            if tag not in tags:
                if len(tags) >= option("GLOBAL_LIMIT", 100):
                    raise ValueError("Limite globale de suivi atteinte.")
                snapshot(db, *observation)
            active = 1
        elif action == "stop":
            active = 0
        elif action in ("favorite", "remove"):
            favorite = int(action == "favorite")
        if active or favorite:
            db.execute("INSERT OR REPLACE INTO club_preferences VALUES(?,?,?,?,?)", (*key, name, favorite, active))
        else:
            db.execute("DELETE FROM club_preferences WHERE account_id=? AND tag=?", key)


def archive_if_active(path, data, stamp):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM club_preferences WHERE tracking=1 AND tag=?", (data["tag"],)).fetchone():
            snapshot(db, data, stamp)


class ClubService:
    def __init__(self, path, factory, metrics, api_pause):
        self.api_pause = api_pause
        self.path, self.factory, self.metrics = path, factory, metrics
        self.interval = option("INTERVAL_MINUTES", 60, 5)
        self.lock = asyncio.Lock()
        self.cache = {}
        self.member_icons = OrderedDict()
        self.requests = deque()
        self.blocked = 0
        self.cycles = deque(maxlen=5)
        self.errors = 0
        self.activations = deque()
        self.resume_at = None

    def reserve_activation(self, account_id):
        now = monotonic()
        while self.activations and self.activations[0][0] <= now - 3600:
            self.activations.popleft()
        if sum(owner == account_id for _, owner in self.activations) >= max(10, option("USER_LIMIT", 3)):
            raise BrawlAPIError("Limite horaire des activations atteinte.", status_code=429)
        self.activations.append((now, account_id))

    async def fetch(self, tag, scheduled=False):
        async with self.lock:
            now = monotonic()
            cached = self.cache.get(tag)
            if cached and now - cached[0] < 180:
                return cached[1]
            while self.requests and self.requests[0] <= now - 60:
                self.requests.popleft()
            if self.api_pause.remaining() or now < self.blocked or (not scheduled and len(self.requests) >= 30):
                raise BrawlAPIError("Limite temporaire atteinte. Réessaie plus tard.", status_code=429)
            settings = Settings.load(player_tag=tag)
            if not scheduled:
                self.requests.append(now)
            origin = "clubs auto" if scheduled else "clubs recherche"
            async with self.factory() as client:
                api = BrawlClient(client, settings, partial(self.metrics.record_api, origin))
                try:
                    raw = await api.club()
                    data = validate_club(raw, tag)
                except BrawlAPIError as error:
                    self.errors += 1
                    if error.status_code == 429:
                        self.api_pause.defer(error.retry_after or 60)
                        self.blocked = monotonic() + max(error.retry_after or 60, 1)
                    raise
            # Même capacité que le cache de 256 clubs de 30 membres, en mémoire uniquement.
            for member in raw["members"]:
                icon = member.get("icon")
                ident = icon.get("id") if isinstance(icon, dict) else None
                if type(ident) is int and ident > 0 and not withdrawn(member["tag"]):
                    self.member_icons[member["tag"]] = ident
                    self.member_icons.move_to_end(member["tag"])
                    if len(self.member_icons) > 256 * 30:
                        self.member_icons.popitem(last=False)
            result = (data, utcnow())
            self.cache[tag] = (now, result)
            if len(self.cache) > 256:
                self.cache.pop(next(iter(self.cache)))
            return result

    async def cycle(self):
        started = utcnow()
        saved = failed = 0
        tags = sorted(await asyncio.to_thread(preferences, self.path))
        if self.resume_at in tags:
            index = tags.index(self.resume_at)
            tags = tags[index:] + tags[:index]
        for tag in tags:
            if self.api_pause.remaining() or monotonic() < self.blocked:
                self.resume_at = tag
                break
            try:
                observation = await self.fetch(tag, scheduled=True)
                await asyncio.to_thread(archive_if_active, self.path, *observation)
                saved += 1
            except BrawlAPIError:
                failed += 1
            except (ConfigurationError, sqlite3.Error):
                self.errors += 1
                failed += 1
            if len(tags) > 1:
                await asyncio.sleep(0.25)
        else:
            self.resume_at = None
        self.cycles.appendleft((started, saved, failed, len(tags) - saved - failed))

    async def run(self):
        while True:
            try:
                await self.cycle()
            except sqlite3.Error:
                self.errors += 1
                logging.getLogger(__name__).warning("Lecture des clubs indisponible")
            await asyncio.sleep(self.interval * 60)
