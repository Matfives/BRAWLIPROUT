import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from bstracker.__main__ import main
from bstracker.commands import Bot
from bstracker.demo import CLUB, PLAYER, Demo
from bstracker.models import SCHEMAS
from bstracker.provider import Unavailable, fetch
from bstracker.service import Service


class Offline(unittest.TestCase):
    def test_preview_offline(self):
        with patch("sys.argv", ["bstracker", "preview", "historique", PLAYER, "--page", "2"]), \
                patch("builtins.print") as out, patch("bstracker.__main__.Settings.load") as settings:
            main()
        settings.assert_not_called()
        embed = json.loads(out.call_args.args[0])
        self.assertIn("FICTIVES", embed["author"]["name"])
        self.assertIn("Page 2/373", embed["footer"]["text"])

    def test_machine_readable_schemas(self):
        for command in SCHEMAS:
            with patch("sys.argv", ["bstracker", "schema", command]), patch("builtins.print") as out:
                main()
            schema = json.loads(out.call_args.args[0])
            self.assertFalse(schema["additionalProperties"])
            self.assertIn("tag" if command != "comparer" else "players", schema["required"])


class Safeguards(unittest.IsolatedAsyncioTestCase):
    async def test_no_global_sync(self):
        async with Bot(Service(Demo()), "https://bstracker.fr") as bot:
            with patch.object(bot.tree, "sync", new_callable=AsyncMock) as sync:
                await bot.setup_hook()
                sync.assert_not_called()
                bot.guild = 123
                await bot.setup_hook()
                sync.assert_awaited_once()
                self.assertEqual(sync.await_args.kwargs["guild"].id, 123)

    async def test_duplicate_member(self):
        data = Demo().payload("classement", (CLUB,))
        data["members"].append(data["members"][0])
        with self.assertRaises(Unavailable):
            await fetch(Mock(read=AsyncMock(return_value=json.dumps(data).encode())), "classement", (CLUB,))

    async def test_rank_delta_without_elo(self):
        data = Demo().payload("ranked", (PLAYER,))
        data.pop("elo")
        with self.assertRaises(Unavailable):
            await fetch(Mock(read=AsyncMock(return_value=json.dumps(data).encode())), "ranked", (PLAYER,))
