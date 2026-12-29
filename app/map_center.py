"""Instantané public des rotations et actualisation hors requêtes HTTP."""
import errno
import json
import logging
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from math import ceil
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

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
MAX_TIMESTAMP = 253402300799
LOGGER = logging.getLogger("uvicorn.error")
ROTATION_URL = API_BASE_URL + "events/rotation"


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
        slot = row.get("slotId")
        if slot is not None:
            if type(slot) is not int or not 0 <= slot < 2**31:
                raise ValueError
            item["slotId"] = slot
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
            if type(state.get(field)) is not int or not 0 <= state[field] <= MAX_TIMESTAMP:
                raise ValueError
        if state["updated"]:
            state["rows"] = normalize(state.get("rows"))
        else:
            state["rows"] = []
        return dict(updated=state["updated"], retry=state["retry"], rows=state["rows"],
                    error=state.get("error") is True)
    except FileNotFoundError:
        return dict(updated=0, retry=0, rows=[])
    except (OSError, ValueError, RecursionError):
        return dict(updated=0, retry=0, rows=[], error=True)


def save_cache(path, state):
    file = NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(file.name)
    try:
        with file:
            body = json.dumps(state, ensure_ascii=False).encode()
            if len(body) > MAX_BYTES:
                raise ValueError("Instantané de rotations trop volumineux")
            file.write(body)
            file.flush()
            os.fsync(file.fileno())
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
    try:
        with writer_lock(path) as acquired:
            if not acquired:
                return "busy"
            state = read_cache(path)
            if now < state["retry"]:
                return "waiting"

            # Réserver la tentative sur disque avant de contacter Supercell.
            state.update(retry=now + TTL, error=True)
            save_cache(path, state)
            try:
                started = monotonic()
                with client.stream("GET", ROTATION_URL,
                                   headers={"Authorization": f"Bearer {token}", "Accept-Encoding": "identity"},
                                   timeout=httpx.Timeout(10, connect=5), follow_redirects=False) as response:
                    if response.status_code != 200:
                        delay = _retry_after_seconds(response.headers.get("Retry-After"))
                        if delay:
                            retry = min(MAX_TIMESTAMP, now + ceil(monotonic() - started + delay))
                            if retry > state["retry"]:
                                state["retry"] = retry
                                save_cache(path, state)
                        return "error"
                    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                        return "error"
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if len(chunk) > MAX_BYTES - len(body) or monotonic() - started > 20:
                            return "error"
                        body.extend(chunk)
                    rows = normalize(json.loads(body))
                    if all(datetime.fromisoformat(r["endTime"]).timestamp() <= now for r in rows):
                        return "error"
                    save_cache(path, dict(updated=now, rows=rows, retry=state["retry"], error=False))
            except (httpx.HTTPError, ValueError, RecursionError):
                return "error"
            return "updated"
    except OSError:
        return "disk_error"


def refresh_automatically(archive, token):
    with httpx.Client(trust_env=False) as client:
        status = refresh(cache_path(archive), client, token, int(datetime.now(timezone.utc).timestamp()))
    if status in {"error", "disk_error"}:
        LOGGER.warning("Rotations Map Center | %s", status)
    elif status == "updated":
        LOGGER.info("Rotations Map Center actualisées.")


def card_key(row):
    event = row["event"]
    if event["id"] is not None:
        return f'{event["mode"]}-{event["id"]}'
    # Sans ID, le lien vaut uniquement pour cette occurrence observée.
    value = json.dumps(row, sort_keys=True, ensure_ascii=False).encode()
    return sha256(value).hexdigest()


def _card(row, now):
    event = row["event"]
    mode, key = event["mode"], event["id"]
    icon = "showdown" if mode in SHOWDOWN_FORMATS else mode
    start, end = (datetime.fromisoformat(row[field]) for field in ("startTime", "endTime"))
    status = "expired" if end.timestamp() <= now else "next" if start.timestamp() > now else "live"
    return dict(start=row["startTime"], end=row["endTime"], status=status,
                start_utc=start.strftime("%d/%m/%Y %H:%M UTC"), end_utc=end.strftime("%d/%m/%Y %H:%M UTC"),
                name=event["map"], key=card_key(row), map_id=key, mode=mode, slot=row.get("slotId"),
                label=MODE_LABELS.get(mode) or present_mode(mode),
                icon=icon if icon in MODE_ICONS else None,
                preview=find_map_preview(event["map"], (key,) if key is not None else ()))


def view(path, now, key=None):
    state = read_cache(path)
    updated = state["updated"]
    error = state.get("error", False) or updated > now
    rows = state["rows"] if updated <= now else []
    if key is None:
        rows = [r for r in rows if datetime.fromisoformat(r["endTime"]).timestamp() > now]
    else:
        rows = [r for r in rows if card_key(r) == key]
    cards = sorted((_card(row, now) for row in rows), key=lambda card: card["start"])
    if key is not None:
        cards.sort(key=lambda card: card["status"] == "expired")
    stamp = datetime.fromtimestamp(updated, timezone.utc) if 0 < updated <= now else None
    return dict(cards=cards, now=now, updated=updated if stamp else 0, error=error, ttl=TTL,
                updated_iso=stamp.isoformat() if stamp else "",
                updated_utc=stamp.strftime("%d/%m/%Y %H:%M UTC") if stamp else "")


if __name__ == "__main__":
    token = os.environ.get("MAP_CENTER_TEST_TOKEN", "").strip()
    if not token:
        raise SystemExit("Jeton de test dédié absent.")
    with httpx.Client(trust_env=False) as client:
        status = refresh(cache_path(load_database_path()), client, token,
                         int(datetime.now(timezone.utc).timestamp()))
    print(status)
    raise SystemExit(int(status in {"error", "disk_error"}))
