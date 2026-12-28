"""Interface privée Discord. Aucune collecte, aucun compte, aucune écriture."""

import os
import re
import secrets
from collections import deque
from contextlib import closing
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from app.config import withdrawn
from app.discord_data import check_visibility, read
from app.sqlite_backup import open_read_only

router = APIRouter()
COMMANDS = {
    "profil",
    "profil-complet",
    "progression",
    "ranked",
    "stats",
    "historique",
    "brawlers",
    "club",
    "classement",
    "comparer",
    "recap",
}
HEADERS = {"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow"}
slots = BoundedSemaphore(2)
lock = Lock()
requests = deque()


def admit():
    with lock:
        now = monotonic()
        while requests and requests[0] <= now - 60:
            requests.popleft()
        if len(requests) >= 120 or not slots.acquire(False):
            return False
        requests.append(now)
        return True


def valid(command, params):
    required = {"tag"} | {
        "comparer": {"tag2"},
        "historique": {"page", "limit"},
        "progression": {"period"},
    }.get(command, set())
    if set(params) != required or len(params.multi_items()) != len(required):
        return False
    if not re.fullmatch(r"[A-Z0-9]{1,32}", params["tag"]):
        return False
    if command in {"club", "classement"}:
        return 2 <= len(params["tag"]) <= 15
    if command == "historique":
        return params["limit"] == "5" and re.fullmatch(r"[1-9][0-9]{0,5}|1000000", params["page"])
    if command == "comparer":
        return params["tag2"] != params["tag"] and re.fullmatch(r"[A-Z0-9]{1,32}", params["tag2"])
    return command != "progression" or params["period"] in {"7", "30", "90", "all"}


@router.get("/internal/discord/v1/{command}", include_in_schema=False)
def discord_read(command: str, request: Request):
    path = os.getenv("BSTRACKER_API_TOKEN_FILE")
    try:
        key = Path(path).read_text(encoding="ascii").strip() if path else os.getenv("BSTRACKER_API_TOKEN", "")
    except (OSError, UnicodeError):
        return Response(status_code=404, headers=HEADERS)
    if (
        len(key) < 32
        or not key.isascii()
        or not key.isprintable()
        or request.headers.get("x-bstracker-internal") != "discord-v1"
        or (command != "health" and command not in COMMANDS)
    ):
        return Response(status_code=404, headers=HEADERS)
    auth = request.headers.getlist("authorization")
    if len(auth) != 1 or not secrets.compare_digest(auth[0].encode(), ("Bearer " + key).encode()):
        return Response(status_code=401, headers=HEADERS)
    if command == "health":
        return Response(status_code=204, headers=HEADERS)
    params = request.query_params
    if not valid(command, params):
        return Response(status_code=400, headers=HEADERS)
    if not admit():
        return Response(status_code=429, headers=HEADERS)
    try:
        tags = ["#" + params[k] for k in ("tag", "tag2") if k in params]
        if command not in {"classement", "club"} and any(map(withdrawn, tags)):
            raise LookupError
        collector = request.app.state.collector
        deadline = monotonic() + 3
        with closing(open_read_only(collector.archive_path)) as db:
            db.execute("PRAGMA busy_timeout=300")
            db.set_progress_handler(lambda: int(monotonic() > deadline), 5000)
            db.execute("BEGIN")
            data = read(db, collector, command, tags, params)
        check_visibility(data, command)
        response = JSONResponse(data, headers=HEADERS)
        cap = 1048576 if command in {"progression", "profil-complet", "recap"} else 65536
        if len(response.body) > cap or monotonic() > deadline:
            return Response(status_code=503, headers=HEADERS)
        return response
    except LookupError:
        return Response(status_code=404, headers=HEADERS)
    except Exception:  # noqa: BLE001 — frontière de confidentialité, refus sans détail.
        # Aucun message SQLite, contenu de profil ou détail d'authentification.
        return Response(status_code=503, headers=HEADERS)
    finally:
        slots.release()
