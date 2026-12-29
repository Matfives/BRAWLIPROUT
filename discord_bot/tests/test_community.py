import json
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock

import discord

from bstracker.commands import Bot
from bstracker.demo import CLUB, OTHER, PLAYER, Demo
from bstracker.guilds import GuildStore
from bstracker.provider import Missing, Unavailable, fetch
from bstracker.service import Query, Service, UserError
from test_bot import SITE, content, interaction, output


class Community(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = GuildStore(folder.name)
        self.demo = Demo()
        self.bot = Bot(Service(self.demo), SITE, store=self.store, allowed=(11,))
        self.addAsyncCleanup(self.bot.close)

    async def invoke(self, cmd, *args, obj=None, **options):
        obj = obj or interaction()
        await self.bot.tree.get_command(cmd).callback(obj, *args, **options)
        return obj

    async def admin(self, cmd, *args, allow=True):
        obj = interaction()
        obj.permissions = discord.Permissions(manage_guild=allow)
        await self.bot.tree.get_command("config").get_command(cmd).callback(obj, *args)
        obj.response.send_message.assert_awaited_once()
        self.assertTrue(obj.response.send_message.await_args.kwargs["ephemeral"])
        return obj.response.send_message.await_args.args[0]

    async def test_beta_servers(self):
        self.bot.allowed = (12, 13)
        self.bot.tree.sync = AsyncMock()
        await self.bot.setup_hook()
        self.assertEqual([call.kwargs["guild"].id for call in self.bot.tree.sync.await_args_list], [12, 13])
        self.assertIn("permission", await self.admin("voir"))
        for cmd, args in [("aide", ()), ("profil", (PLAYER,))]:
            self.assertIn("indisponible", output(await self.invoke(cmd, *args))["embed"].description)

    async def test_missing_image_permission(self):
        self.store.change(11, "ajouter", 123)
        obj = interaction()
        obj.app_permissions = discord.Permissions(view_channel=True, send_messages=True, embed_links=True)
        self.bot.renderer.create = AsyncMock()
        await self.invoke("profil", PLAYER, obj=obj)
        self.bot.renderer.create.assert_not_awaited()
        obj.followup.send.assert_not_awaited()
        self.assertIn("Permissions", output(obj)["embed"].description)

    async def test_admin_permissions_and_persistence(self):
        target = Mock(guild_id=11, id=123, type=discord.ChannelType.text)
        self.assertIn("permission", await self.admin("ajouter", target, allow=False))
        self.assertEqual(self.store.read(11).channels, [])
        await self.admin("ajouter", target)
        await self.admin("ajouter", target)
        await self.admin("ajouter", Mock(guild_id=11, id=456, type=discord.ChannelType.text))
        await self.admin("club", "2club")
        await self.admin("visibilite", "privee")
        self.assertIn(CLUB, await self.admin("voir"))
        restored = GuildStore(self.store.root).read(11)
        self.assertEqual(restored.channels, [123, 456])
        self.assertFalse(restored.public)
        self.assertEqual(restored.club, CLUB)
        self.assertEqual(self.store.read(12).channels, [])
        await self.admin("retirer", target)
        self.assertEqual(self.store.read(11).channels, [456])
        await self.admin("club")
        self.assertIsNone(self.store.read(11).club)
        await self.admin("reinitialiser", True)
        self.assertFalse(self.store.path(11).exists())

    async def test_reject_cross_guild_and_voice(self):
        for guild, kind in [(12, discord.ChannelType.text), (11, discord.ChannelType.voice)]:
            answer = await self.admin("ajouter", Mock(guild_id=guild, id=123, type=kind))
            self.assertIn("salon textuel", answer)
        self.assertEqual(self.store.read(11).channels, [])

    async def test_unconfigured_and_wrong_channel(self):
        self.demo.read = AsyncMock()
        obj = await self.invoke("profil", PLAYER)
        self.assertIn("Aucun salon", output(obj)["embed"].description)
        self.store.change(11, "ajouter", 456)
        obj = await self.invoke("profil", PLAYER)
        self.assertIn("<#456>", output(obj)["embed"].description)
        obj.followup.send.assert_not_called()
        self.demo.read.assert_not_called()

    async def test_invalid_config_blocks_even_private(self):
        for text in ['{}', '{"guild":12,"public":true,"channels":[123]}',
                     '{"guild":11,"public":"true","channels":[123]}', 'bad']:
            self.store.path(11).write_text(text)
            obj = await self.invoke("profil", PLAYER, prive=True)
            self.assertIn("Configuration", output(obj)["embed"].description)
            obj.followup.send.assert_not_called()
        await self.admin("reinitialiser", True)
        self.assertFalse(self.store.path(11).exists())

    async def test_default_public_and_private_override(self):
        self.store.change(11, "ajouter", 123)
        obj = await self.invoke("profil", PLAYER)
        obj.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        sent = obj.followup.send.await_args.kwargs
        self.assertFalse(sent["ephemeral"])
        self.assertNotIn("view", sent)
        self.assertTrue(sent["files"][0].fp.read().startswith(b"\x89PNG"))
        self.assertEqual(sent["allowed_mentions"].to_dict()["parse"], [])
        obj.delete_original_response.assert_awaited_once()
        private = await self.invoke("profil", PLAYER, prive=True)
        private.followup.send.assert_not_called()
        self.assertEqual(len(output(private)["attachments"]), 1)
        self.store.change(11, "visibilite", "privee")
        obj = await self.invoke("profil-complet", PLAYER)
        obj.followup.send.assert_not_called()
        self.assertEqual(len(output(obj)["attachments"]), 5)

    async def test_implicit_club(self):
        self.store.change(11, "ajouter", 123)
        self.store.change(11, "club", "2club")
        for cmd in ("club", "classement"):
            obj = await self.invoke(cmd, prive=True)
            self.assertIn(CLUB, output(obj)["embed"].title)

    async def test_sensitive_errors_remain_private(self):
        self.store.change(11, "ajouter", 123)
        for tag in ("#RETIRE", "#PANNE", "@here"):
            obj = await self.invoke("profil", tag)
            obj.followup.send.assert_not_called()
            self.assertNotIn(tag, content(output(obj)["embed"]))
            self.assertFalse(output(obj).get("attachments"))

    async def test_shutdown_during_render(self):
        self.store.change(11, "ajouter", 123)

        async def shutdown(*args):
            await self.bot.close()
            return [b"not published"]

        self.bot.renderer.create = shutdown
        obj = await self.invoke("profil", PLAYER)
        obj.followup.send.assert_not_awaited()
        self.assertNotIn("attachments", output(obj))

    async def test_withdrawal_during_render(self):
        self.store.change(11, "ajouter", 123)

        async def change(*args):
            self.demo.withdrawn.add(OTHER)
            return [b"never send"]

        self.bot.renderer.create = change
        for cmd, args in [("comparer", (PLAYER, OTHER)), ("club", (CLUB,)),
                          ("classement", (CLUB,)), ("profil-complet", (PLAYER,))]:
            self.demo.withdrawn.discard(OTHER)
            obj = await self.invoke(cmd, *args)
            obj.followup.send.assert_not_called()
            self.assertEqual(output(obj)["attachments"], [])
            self.assertNotIn(OTHER, content(output(obj)["embed"]))

    async def test_config_revoked_during_render(self):
        self.store.change(11, "ajouter", 123)

        async def change(*args):
            self.store.change(11, "retirer", 123)
            return [b"never send"]

        self.bot.renderer.create = change
        obj = await self.invoke("profil", PLAYER)
        obj.followup.send.assert_not_called()
        self.assertEqual(output(obj)["attachments"], [])

    async def test_navigation_clears_public_page(self):
        self.store.change(11, "ajouter", 123)
        obj = await self.invoke("classement", CLUB)
        view = obj.followup.send.await_args.kwargs["view"]
        self.store.change(11, "visibilite", "privee")
        click = interaction()
        await view.next_page.callback(click)
        self.assertIsNone(output(click)["view"])
        self.assertEqual(output(click)["attachments"], [])
        self.assertTrue(click.followup.send.await_args.kwargs["ephemeral"])
        self.assertNotIn(CLUB, content(output(click)["embed"]))

    async def test_public_history_no_file(self):
        self.store.change(11, "ajouter", 123)
        obj = await self.invoke("historique", PLAYER)
        self.assertNotIn("files", obj.followup.send.await_args.kwargs)
        self.assertFalse(obj.followup.send.await_args.kwargs["ephemeral"])

    async def test_history_jump_large(self):
        self.store.change(11, "ajouter", 123)
        self.demo.total = 100_003
        obj = await self.invoke("historique", PLAYER, page=20001, prive=True)
        self.assertEqual(len(output(obj)["embed"].fields), 3)
        self.assertTrue(output(obj)["view"].next_page.disabled)
        self.assertIn("20001/20001", output(obj)["embed"].footer.text)

    async def test_navigation_reloads_next_page(self):
        self.store.change(11, "ajouter", 123)
        self.demo.read = AsyncMock(wraps=self.demo.read)
        obj = await self.invoke("historique", PLAYER, prive=True)
        await output(obj)["view"].next_page.callback(interaction())
        self.assertEqual([call.kwargs for call in self.demo.read.await_args_list],
                         [{"page": "1", "limit": "5"}, {"page": "2", "limit": "5"}])


class Contract(unittest.IsolatedAsyncioTestCase):
    async def test_page_bounds(self):
        for page in [0, -1, 1000001]:
            with self.assertRaises(Unavailable):
                await fetch(Demo(), "historique", (PLAYER,), page=page)
        with self.assertRaises(Missing):
            await fetch(Demo(total=6), "historique", (PLAYER,), page=3)
        source = Mock(read=AsyncMock(return_value=await Demo().read("historique", (PLAYER,))))
        with self.assertRaises(Unavailable):
            await fetch(source, "historique", (PLAYER,), page=2)

    async def test_period_selection(self):
        for period in ("7", "30", "90", "all"):
            data = await fetch(Demo(), "progression", (PLAYER,), period=period)
            self.assertEqual(data.period, period)
            self.assertEqual(len(data.trend.elo), 181 if period == "all" else int(period)+1)
        with self.assertRaises(UserError):
            Query.parse("progression", (PLAYER,), period="365")

    async def test_demo_period_consistency(self):
        for command, period in (("stats", "7"), ("profil-complet", "all")):
            data = await fetch(Demo(), command, (PLAYER,))
            trend = await fetch(Demo(), "progression", (PLAYER,), period=period)
            self.assertEqual(data.results, trend.results)
        self.assertEqual(data.results.total, (await fetch(Demo(), "historique", (PLAYER,))).total)

    async def test_nested_privacy(self):
        for cmd, tag, branch in [("profil-complet", PLAYER, "allies"), ("club", CLUB, "leaders")]:
            for invalid in [{"visibility": "withdrawn"}, {"email": "hidden@example.invalid"}]:
                payload = Demo().payload(cmd, (tag,))
                payload[branch][0].update(invalid)
                source = Mock(read=AsyncMock(return_value=json.dumps(payload).encode()))
                with self.assertRaises(Unavailable):
                    await fetch(source, cmd, (tag,))

    async def test_comparison_partial_unavailable(self):
        with self.assertRaises(UserError):
            await Service(Demo()).execute(1, 1, Query.parse("comparer", [PLAYER, "#RETIRE"]))
