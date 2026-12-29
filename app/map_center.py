"""Rotations publiques. Seule la commande manuelle effectue une requête."""
import errno
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

from app.battle_types import SHOWDOWN_FORMATS
from app.battle_time import parse_battle_time
from app.brawl_api import API_BASE_URL, _retry_after_seconds
from app.config import load_database_path
from app.map_previews import find_map_preview
from app.presentation import present_mode
from app.trophy_map_stats import MODE_ICONS, MODE_LABELS

TTL = 900
MAX_BYTES = 262144


def cache_path(archive: Path) -> Path:
    return archive.with_suffix(".rotations.json")


def normalize(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
        raise ValueError
    events = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("event"), dict):
            raise ValueError
        event = row["event"]
        start = parse_battle_time(row.get("startTime"))
        end = parse_battle_time(row.get("endTime"))
        mode, name, key = event.get("mode"), event.get("map"), event.get("id")
        if (not start or not end or start >= end
                or not isinstance(mode, str) or not re.fullmatch("[a-zA-Z0-9_]{1,64}", mode)
                or not isinstance(name, str) or not 1 <= len(name.strip()) <= 100
                or not name.isprintable()
                or key is not None and (type(key) is not int or not 0 < key < 2**31)):
            raise ValueError
        item = {"startTime": start.isoformat(), "endTime": end.isoformat(),
                "event": {"mode": mode, "map": name.strip(), "id": key}}
        if item not in events:
            events.append(item)
    return events


def read_cache(path):
    try:
        with path.open("rb") as file:
            data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError
        state = json.loads(data)
        if not isinstance(state, dict):
            raise ValueError
        for field in ("updated", "retry"):
            if type(state.get(field)) is not int or not 0 <= state[field] <= 253402300799:
                raise ValueError
        if state["updated"]:
            state["rows"] = normalize(state.get("rows"))
        else:
            state["rows"] = []
        return state
    except FileNotFoundError:
        return dict(updated=0, retry=0, rows=[])
    except (OSError, ValueError, RecursionError):
        return dict(updated=0, retry=0, rows=[], error=True)


def save_cache(path, state):
    file = NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(file.name)
    try:
        with file:
            file.write(json.dumps(state, ensure_ascii=False).encode())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def writer_lock(path):
    """Le noyau libère le verrou à la fermeture. Ne jamais dissocier le fichier."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".guard").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            yield False
        else:
            yield True


def refresh(path, client, token, now):
    with writer_lock(path) as acquired:
        if not acquired:
            return "busy"
        state = read_cache(path)
        if now < state["retry"]:
            return "waiting"
        state["retry"] = now + TTL
        try:
            with client.stream("GET", API_BASE_URL + "events/rotation",
                               headers={"Authorization": f"Bearer {token}"},
                               timeout=httpx.Timeout(10, connect=5), follow_redirects=False) as response:
                if response.status_code == 429:
                    delay = _retry_after_seconds(response.headers.get("Retry-After")) or 0
                    state["retry"] = min(253402300799, now + max(TTL, ceil(delay)))
                if response.status_code != 200:
                    raise ValueError
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise ValueError
                rows = normalize(json.loads(body))
                if all(datetime.fromisoformat(r["endTime"]).timestamp() <= now for r in rows):
                    raise ValueError
                state.update(updated=now, rows=rows, error=False)
        except (httpx.HTTPError, ValueError, RecursionError):
            state["error"] = True
        save_cache(path, state)
        return "error" if state["error"] else "updated"


def view(path, now):
    state = read_cache(path)
    updated = state["updated"]
    if updated > now:
        return dict(cards=[], now=now, updated=0, error=True, ttl=TTL)
    cards = []
    for row in state["rows"]:
        if datetime.fromisoformat(row["endTime"]).timestamp() <= now:
            continue
        event = row["event"]
        mode, key = event["mode"], event["id"]
        icon = "showdown" if mode in SHOWDOWN_FORMATS else mode
        cards.append(dict(start=row["startTime"], end=row["endTime"], name=event["map"],
                          label=MODE_LABELS.get(mode) or present_mode(mode),
                          icon=icon if icon in MODE_ICONS else None,
                          preview=find_map_preview(event["map"], (key,) if key else ())))
    return dict(cards=sorted(cards, key=lambda card: card["start"]), now=now,
                updated=updated, error=state.get("error", False), ttl=TTL)


if __name__ == "__main__":
    token = os.environ.get("MAP_CENTER_TEST_TOKEN", "").strip()
    if not token:
        raise SystemExit("Jeton de test dédié absent.")
    with httpx.Client(trust_env=False) as client:
        status = refresh(cache_path(load_database_path()), client, token,
                         int(datetime.now(timezone.utc).timestamp()))
    print(status)
    raise SystemExit(int(status == "error"))
