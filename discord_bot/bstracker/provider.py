"""Transport en lecture seule et validation commune aux deux fournisseurs."""

from typing import Protocol

import aiohttp
from pydantic import ValidationError

from .models import SCHEMAS, Comparison, Model


class Unavailable(Exception):
    pass


class Missing(Exception):
    pass


class Busy(Exception):
    pass


class Source(Protocol):
    async def read(self, command: str, tags: tuple[str, ...], **params) -> bytes: ...


async def fetch(source: Source, command: str, tags: tuple[str, ...], *, page=1, period="7") -> Model:
    params = {}
    if command == "historique":
        if not 1 <= page <= 1_000_000:
            raise Unavailable
        params = {"page": str(page), "limit": "5"}
    elif command == "progression":
        if period not in {"7", "30", "90", "all"}:
            raise Unavailable
        params = {"period": period}
    raw = await source.read(command, tags, **params)
    try:
        data = SCHEMAS[command].model_validate_json(raw)
    except ValidationError:
        # L'erreur détaillée peut contenir des valeurs privées.
        raise Unavailable from None
    received = tuple(p.tag for p in data.players) if isinstance(data, Comparison) else (data.tag,)
    if received != tags:
        raise Unavailable
    if command == "historique" and data.page != page:
        raise Unavailable
    if command == "progression" and data.period != period:
        raise Unavailable
    return data


class InternalAPI:
    def __init__(self, session: aiohttp.ClientSession, origin: str, token: str):
        self.session = session
        self.base = origin + "/internal/discord/v1/"
        self.headers = {"X-BSTracker-Internal": "discord-v1", "Authorization": f"Bearer {token}", "Cache-Control": "no-store",
                        "Accept": "application/json", "Accept-Encoding": "identity"}

    async def ready(self):
        try:
            async with self.session.get(
                self.base + "health", headers=self.headers, allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=3),
            ) as response:
                return response.status == 204
        except (TimeoutError, aiohttp.ClientError):
            return False

    async def read(self, command, tags, **options):
        if command not in SCHEMAS:
            raise Unavailable
        params = {"tag": tags[0][1:], **options}
        if len(tags) == 2:
            params["tag2"] = tags[1][1:]
        try:
            async with self.session.get(
                self.base + command, params=params, headers=self.headers,
                allow_redirects=False, timeout=aiohttp.ClientTimeout(total=4, connect=2),
            ) as response:
                if response.status in (404, 410):
                    raise Missing
                if response.status == 429:
                    raise Busy
                if (response.status != 200 or response.content_type != "application/json"
                        or response.headers.get("Content-Encoding", "identity") != "identity"):
                    raise Unavailable
                body = bytearray()
                async for part in response.content.iter_chunked(8192):
                    body.extend(part)
                    if len(body) > (1048576 if command in {"progression", "profil-complet", "recap"} else 65536):
                        raise Unavailable
                return bytes(body)
        except TimeoutError:
            raise
        except aiohttp.ClientError:
            raise Unavailable from None
