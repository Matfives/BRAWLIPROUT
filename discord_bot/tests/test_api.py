import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from bstracker.config import Settings
from bstracker.demo import CLUB, OTHER, PLAYER, Demo
from bstracker.provider import InternalAPI, Unavailable, fetch
from bstracker.service import Query, Service, UserError


class SettingsTests(unittest.TestCase):
    def test_require_secret_and_https(self):
        for origin in ["", "http://example.invalid", "https://a@b", "https://a/path", "https://a?b"]:
            with patch.dict(os.environ, {"BSTRACKER_API_ORIGIN": origin, "DISCORD_TOKEN": "sample-d",
                                        "BSTRACKER_API_TOKEN": "sample-b"}, clear=True):
                with self.assertRaises(ValueError):
                    Settings.load()
        with patch.dict(os.environ, {"BSTRACKER_API_ORIGIN": "https://example.invalid"}, clear=True):
            with self.assertRaises(ValueError):
                Settings.load()

    def test_private_origin_and_servers(self):
        env = dict(BSTRACKER_API_ORIGIN="http://app:8000", BSTRACKER_API_TOKEN="sample-b" * 5,
                   DISCORD_TOKEN="sample-d", DISCORD_ALLOWED_GUILDS="12,13,12")
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(ValueError):
                Settings.load()
            os.environ["BSTRACKER_PRIVATE_DOCKER"] = "1"
            self.assertEqual(Settings.load().allowed, (12, 13))
            for key, value in (("DISCORD_ALLOWED_GUILDS", ""), ("DISCORD_ALLOWED_GUILDS", "0"),
                               ("DISCORD_TEST_GUILD", "11"), ("BSTRACKER_API_TOKEN", "short"),
                               ("BSTRACKER_API_ORIGIN", "http://app:8000.example.invalid"),
                               ("BSTRACKER_API_ORIGIN", "http://localhost:8000")):
                with patch.dict(os.environ, {key: value}), self.assertRaises(ValueError):
                    Settings.load()

    def test_explicit_config(self):
        env = dict(BSTRACKER_API_ORIGIN="https://internal.invalid:8443/", BSTRACKER_API_TOKEN="sample-b" * 5,
                   DISCORD_TOKEN="sample-d", DISCORD_TEST_GUILD="123", BSTRACKER_SITE="https://brawliprout.fr")
        with patch.dict(os.environ, env, clear=True):
            cfg = Settings.load()
            self.assertEqual(cfg.origin, "https://internal.invalid:8443")
            self.assertEqual(cfg.guild, 123)
            self.assertNotIn("sample", repr(cfg))
            os.environ["BSTRACKER_SITE"] = "https://example.invalid"
            with self.assertRaises(ValueError):
                Settings.load()


class HTTP(unittest.IsolatedAsyncioTestCase):
    """Le seul serveur joint par ces tests écoute sur la boucle locale."""

    async def asyncSetUp(self):
        self.calls = []
        self.status = 200
        self.payload = await Demo().read("profil", (PLAYER,))
        self.mime = "application/json"
        self.delay = 0

        async def handler(request):
            self.calls.append((request.method, request.path, dict(request.query),
                               request.headers.get("Authorization"), request.headers.get("Cache-Control")))
            await asyncio.sleep(self.delay)
            return web.Response(body=self.payload, status=self.status, content_type=self.mime,
                                headers={"Location": "/unexpected"} if self.status == 302 else {})

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handler)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()
        self.session = aiohttp.ClientSession(auto_decompress=False)
        self.api = InternalAPI(self.session, str(self.server.make_url("/")).rstrip("/"), "fixture")
        self.query = Query.parse("profil", [PLAYER])

    async def asyncTearDown(self):
        await self.session.close()
        await self.server.close()

    async def test_health(self):
        self.payload = b""
        for code in (204, 401, 404, 302, 503):
            self.status = code
            self.assertEqual(await self.api.ready(), code == 204)
        self.assertEqual(len(self.calls), 5)
        self.assertTrue(all(call[1] == "/internal/discord/v1/health" for call in self.calls))

    async def test_get_only_one_call_for_both_players(self):
        self.payload = await Demo().read("comparer", (PLAYER, OTHER))
        answer = await Service(self.api).execute(1, 1, Query.parse("comparer", [PLAYER, OTHER]))
        self.assertEqual(answer.players[1].name, "Orion")
        self.assertEqual(self.calls, [("GET", "/internal/discord/v1/comparer",
                                      {"tag": PLAYER[1:], "tag2": OTHER[1:]}, "Bearer fixture", "no-store")])

    async def test_all_http_errors_no_redirect_no_leak(self):
        self.payload = b"private detail"
        for code, expected in [(302, "indisponibles"), (401, "indisponibles"), (403, "indisponibles"),
                               (404, "introuvable"), (410, "introuvable"), (429, "trop de demandes"),
                               (503, "indisponibles")]:
            self.status = code
            with self.assertRaisesRegex(UserError, expected) as caught:
                await Service(self.api).execute(1, 1, self.query)
            self.assertNotIn("private", str(caught.exception))
        self.assertEqual(len(self.calls), 7)

    async def test_reject_html_and_large_responses(self):
        self.mime = "text/html"
        with self.assertRaises(Unavailable):
            await self.api.read("profil", (PLAYER,))
        self.mime = "application/json"
        self.payload += b" " * 65536
        with self.assertRaises(Unavailable):
            await self.api.read("profil", (PLAYER,))

    async def test_timeout(self):
        self.delay = 0.2
        timeout = aiohttp.ClientTimeout(total=0.05)
        with patch("bstracker.provider.aiohttp.ClientTimeout", return_value=timeout):
            with self.assertRaisesRegex(UserError, "trop de temps"):
                await Service(self.api).execute(1, 1, self.query)

    async def test_connection_refused(self):
        # Windows peut attendre le délai de connexion sur un port fermé.
        with patch.object(self.session, "get", side_effect=aiohttp.ClientConnectionError()):
            with self.assertRaisesRegex(UserError, "indisponibles"):
                await Service(self.api).execute(1, 1, self.query)

    async def test_unexpected_or_private_data_rejected(self):
        for update in ({"tag": OTHER}, {"visibility": "withdrawn"}, {"visibility": None},
                       {"email": "hidden@example.invalid"}, {"name": "hidden@example.invalid"},
                       {"level": True}, {"trophies": -1}, {"observed_at": "2025-01-01T10:00:00"}):
            self.payload = json.dumps(Demo().payload("profil", (PLAYER,)) | update).encode()
            with self.assertRaisesRegex(UserError, "indisponibles"):
                await Service(self.api).execute(1, 1, self.query)
        self.payload = b"{"
        with self.assertRaises(Unavailable):
            await fetch(self.api, "profil", (PLAYER,))

    async def test_reject_nested_withdrawals_or_swapped_comparisons(self):
        for cmd, tags, field in [("classement", (CLUB,), "members"),
                                 ("comparer", (PLAYER, OTHER), "players")]:
            payload = Demo().payload(cmd, tags)
            payload[field][1]["visibility"] = "withdrawn"
            self.payload = json.dumps(payload).encode()
            with self.assertRaises(Unavailable):
                await fetch(self.api, cmd, tags)
        self.payload = await Demo().read("comparer", (OTHER, PLAYER))
        with self.assertRaises(Unavailable):
            await fetch(self.api, "comparer", (PLAYER, OTHER))

    async def test_inconsistent_stats(self):
        for update in [{"first": "2027-01-01T00:00:00Z"}, {"picks": [{"name": "A", "games": 1000}]}]:
            raw = json.dumps(Demo().payload("stats", (PLAYER,)) | update).encode()
            with self.assertRaises(Unavailable):
                await fetch(Mock(read=AsyncMock(return_value=raw)), "stats", (PLAYER,))
