import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import discord

from bstracker.__main__ import connect
from bstracker.commands import Bot
from bstracker.config import Settings
from bstracker.demo import Demo, PLAYER
from bstracker.guilds import GuildStore
from bstracker.service import Query, Saturated, Service, UserError
from test_bot import SITE, content, interaction, output


def settings(**values):
    with patch.dict(os.environ, dict(BSTRACKER_API_ORIGIN="https://internal.invalid",
                                     DISCORD_TOKEN="fake", BSTRACKER_API_TOKEN="a"*32, **values), clear=True):
        return Settings.load()


class Public(unittest.IsolatedAsyncioTestCase):
    def test_strict_modes(self):
        for env in ({}, dict(DISCORD_PUBLIC_MODE="true"), dict(DISCORD_PUBLIC_MODE="0"),
                    dict(DISCORD_TEST_GUILD="1,2"), dict(DISCORD_PUBLIC_MODE="1", DISCORD_TEST_GUILD="1"),
                    dict(DISCORD_PUBLIC_MODE="1", DISCORD_ALLOWED_GUILDS="1"),
                    dict(DISCORD_TEST_GUILD="1", DISCORD_BLOCKED_GUILDS="01"),
                    dict(DISCORD_ALLOWED_GUILDS="1,2", DISCORD_BLOCKED_GUILDS="2"),
                    dict(DISCORD_PUBLIC_MODE="1", DISCORD_BLOCKED_GUILDS="1,"),
                    dict(DISCORD_PUBLIC_MODE="1", DISCORD_BLOCKED_GUILDS="1,"*500+"2")):
            with self.subTest(env=env), self.assertRaises(ValueError):
                settings(**env)
        self.assertFalse(settings(DISCORD_TEST_GUILD="1").public_mode)

    async def test_start_without_network(self):
        for env, targets in [(dict(DISCORD_TEST_GUILD="11"), [11]),
                             (dict(DISCORD_ALLOWED_GUILDS="11,12"), [11, 12]),
                             (dict(DISCORD_PUBLIC_MODE="1", DISCORD_BLOCKED_GUILDS="13"), [None])]:
            async def simulate(bot, token):
                self.assertEqual(token, "fake")
                bot.tree.sync = AsyncMock()
                await bot.setup_hook()
                self.assertEqual([getattr(c.kwargs.get("guild"), "id", None)
                                  for c in bot.tree.sync.await_args_list], targets)
                self.assertTrue(bot.permits(11))
                self.assertFalse(bot.permits(None))
                self.assertFalse(bot.permits(13))
                self.assertEqual(bot.permits(999), targets == [None])
                for cmd in bot.tree.get_commands():
                    payload = cmd.to_dict(bot.tree)
                    self.assertEqual(payload["contexts"], [0])
                    self.assertEqual(payload["integration_types"], [0])

            with patch("bstracker.__main__.InternalAPI.ready", AsyncMock(return_value=True)), \
                    patch.object(Bot, "start", simulate):
                await connect(settings(**env))

    async def test_install_and_restrict(self):
        with tempfile.TemporaryDirectory() as root:
            store = GuildStore(root)
            async with Bot(Service(Demo()), SITE, store=store, public_mode=True, blocked=(12,)) as bot:
                async def invoke(name, *args, guild=11, admin=False, user=22):
                    obj = interaction(guild, user)
                    obj.permissions = discord.Permissions(manage_guild=admin)
                    if await bot.tree.interaction_check(obj):
                        await bot.tree.get_command(name).callback(obj, *args)
                    return obj

                for guild in (None, 12):
                    denied = await invoke("aide", guild=guild)
                    self.assertTrue(denied.response.send_message.await_args.kwargs["ephemeral"])
                    denied.response.defer.assert_not_awaited()
                with patch.object(Bot, "application_id", new_callable=PropertyMock, return_value=12345):
                    help_text = content(output(await invoke("aide"))["embed"])
                self.assertIn("https://discord.com/oauth2/authorize?client_id=12345", help_text)
                self.assertIn("Gérer le serveur", help_text)
                self.assertIn("Aucun salon", output(await invoke("profil", PLAYER))["embed"].description)
                self.assertFalse(store.path(11).exists())
                channel = Mock(guild_id=11, id=123, type=discord.ChannelType.text)
                for admin in (False, True):
                    obj = interaction()
                    obj.permissions = discord.Permissions(manage_guild=admin)
                    self.assertTrue(await bot.tree.interaction_check(obj))
                    await bot.tree.get_command("config").get_command("ajouter").callback(obj, channel)
                    self.assertEqual(store.path(11).exists(), admin)
                (await invoke("profil", PLAYER)).followup.send.assert_awaited_once()
                self.assertIn("Aucun salon", output(await invoke("profil", PLAYER, guild=14))["embed"].description)
                self.assertEqual(bot.service.metrics["commands"], 8)
                await bot.on_guild_join(Mock(id=123456))
                await bot.on_guild_remove(Mock(id=123456))
                await bot.tree.on_error(obj, ValueError("sensitive"))
                with patch("builtins.print") as log:
                    bot.report()
                report = json.loads(log.call_args.args[0])
                self.assertEqual([report[k] for k in ("joins", "leaves", "errors")], [1, 1, 1])
                self.assertNotIn("sensitive", str(report))
                self.assertNotIn("123456", str(report))

    def test_v14_capacity_and_restart(self):
        with tempfile.TemporaryDirectory() as root:
            store = GuildStore(root)
            store.capacity = 1
            store.path(9).write_text('{"guild":9,"channels":[11],"public":false,"club":"#AB"}')
            with self.assertRaises(Saturated):
                store.change(10, "ajouter", 12)
            store.change(9, "ajouter", 13)
            config = GuildStore(root).read(9)
            self.assertEqual((config.channels, config.public, config.club), ([11, 13], False, "#AB"))
            store.change(9, "reinitialiser")
            store.change(10, "ajouter", 12)
            self.assertEqual(GuildStore(root).read(10).channels, [12])

    async def test_cross_server_limits(self):
        now = [0]
        service = Service(Demo(), lambda: now[0])
        for _ in range(6):
            service.limit(1, 1)
        for _ in range(100):
            with self.assertRaises(UserError):
                service.limit(1, 1)
        for guild in range(2, 76):
            service.limit(guild, guild)
        for guild in range(76, 5000):
            with self.assertRaises(UserError):
                service.limit(guild, guild)
        self.assertLessEqual(len(service.windows), 161)
        now[0] = 10
        query = Query.parse("profil", [PLAYER])
        for guild in range(1, 61):
            await service.execute(guild, guild, query)
            await service.execute(guild, guild, query, recheck=True)
        for recheck in (True, False):
            with self.assertRaises(Saturated):
                await service.execute(900, 2, query, recheck=recheck)
        now[0] = 70
        await service.execute(900, 2, query)

    async def test_parallel_saturation(self):
        gate = asyncio.Event()
        source = Demo()
        read = source.read

        async def hold(*args, **kwargs):
            await gate.wait()
            return await read(*args, **kwargs)

        source.read = hold
        service = Service(source)
        query = Query.parse("profil", [PLAYER])
        tasks = [asyncio.create_task(service.execute(i, i, query)) for i in range(1, 101)]
        await asyncio.sleep(0)
        gate.set()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        self.assertEqual(sum(isinstance(r, Saturated) for r in results), 72)
        self.assertEqual(sum(type(r) is UserError for r in results), 20)
        self.assertEqual(sum(not isinstance(r, Exception) for r in results), 8)
