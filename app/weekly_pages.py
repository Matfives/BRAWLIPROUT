"""Lecture publique des seuls champs de jeu nécessaires au bilan."""

import os
import sqlite3
from collections import deque
from datetime import date, datetime, timezone
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.parse import urlencode

from fastapi import APIRouter, Request

from app.account_pages import NO_STORE
from app.club_pages import club_tag
from app.config import ConfigurationError, normalize_tag, _read_local_env
from app.presentation import as_dict, text_or
from app.game_images import game_image, member_icon, player_icon, rank_info
from app.weekly import KINDS, WEEK, monday, recap


def threshold():
    key = "BRAWL_RECAP_MIN_GAMES"
    try:
        return max(1, int(os.getenv(key) or _read_local_env().get(key) or 5))
    except ValueError:
        return 5


def weekly_router(templates):
    router = APIRouter()
    slots = BoundedSemaphore(4)
    lock = Lock()
    recent = deque()

    @router.api_route("/recaps", methods=["GET", "HEAD"])
    def weekly(request: Request, tag: str = "", type_bilan: str = "trophees", semaine: str | None = None):
        now = datetime.now(timezone.utc)
        current = monday(now)

        def error(status, message):
            headers = dict(NO_STORE)
            if status == 429:
                headers["Retry-After"] = "60"
            return templates.TemplateResponse(
                request=request, name="weekly.html", headers=headers, status_code=status,
                context=dict(error=message, kind=type_bilan if type_bilan in KINDS else "trophees",
                             kinds=KINDS, tag="", current=current, day=current - WEEK),
            )

        try:
            if type_bilan not in KINDS or len(tag) > 32:
                raise ValueError
            key = (club_tag(tag) if type_bilan == "club" else normalize_tag(tag)) if tag else ""
            day = date.fromisoformat(semaine) if semaine is not None else current - WEEK
            if (semaine is not None and day.isoformat() != semaine) or day.weekday() or day.year < 2017 or day > current:
                raise ValueError
        except (ValueError, ConfigurationError):
            return error(422, "Vérifie le tag, le type et le lundi choisi.")
        context = dict(kind=type_bilan, kinds=KINDS, tag=key, current=current, day=day)
        if key:
            with lock:
                stamp = monotonic()
                while recent and recent[0] <= stamp - 60:
                    recent.popleft()
                if len(recent) >= 180 or not slots.acquire(False):
                    return error(429, "Réessaie dans un instant.")
                recent.append(stamp)
            collector = request.app.state.collector
            try:
                context.update(recap(collector.archive_path, key, type_bilan, day, now, threshold()))
                if semaine is None and not context.get("available"):
                    provisional = recap(collector.archive_path, key, type_bilan, current, now, threshold())
                    if provisional.get("available"):
                        day = current
                        context.update(provisional, automatic_week=True)
            except sqlite3.Error:
                return error(503, "Archive temporairement indisponible.")
            finally:
                slots.release()
            club = type_bilan == "club"
            cached = None if club else collector.latest(key)
            profile = as_dict(cached.profile) if cached else {}
            context["avatar"] = game_image("club-badges", context.get("badge")) if club else (
                player_icon(profile) or member_icon(collector, key)
            )
            if context.get("ranks"):
                context["ranks"] = [rank_info(name)[0] for name in context["ranks"]]
            context["name"] = text_or(profile.get("name"), "") or context.get("name") or key
            context["link"] = "/recaps?" + urlencode(dict(tag=key[1:], type_bilan=type_bilan, semaine=day.isoformat()))
        return templates.TemplateResponse(request=request, name="weekly.html", context=context, headers=NO_STORE)

    return router
