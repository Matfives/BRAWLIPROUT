import json
import unittest
import discord
from bstracker.guilds import Policy
from unittest.mock import AsyncMock, Mock

from bstracker.commands import Bot, Pager
from bstracker.demo import CLUB, OTHER, PLAYER, Demo, results
from bstracker.models import Results
from bstracker.provider import Missing, Unavailable, fetch
from bstracker.render import NAMES, pages, render
from bstracker.service import Query, Service, UserError, normalize

SITE = "https://bstracker.fr"
EXAMPLES = {
    "profil-complet": (PLAYER,), "brawlers": (PLAYER,), "progression": (PLAYER,),
    "aide": (), "profil": (PLAYER,), "stats": (PLAYER,), "historique": (PLAYER,),
    "ranked": (PLAYER,), "club": (CLUB,), "classement": (CLUB,),
    "recap": (PLAYER,), "comparer": (PLAYER, OTHER),
}


def interaction(guild=11, user=22):
    obj = Mock(guild_id=guild, channel_id=123)
    obj.user.id = user
    obj.response.defer = AsyncMock()
    obj.response.send_message = AsyncMock()
    obj.edit_original_response = AsyncMock()
    obj.followup.send = AsyncMock()
    obj.delete_original_response = AsyncMock()
    return obj


def output(obj):
    return obj.edit_original_response.await_args.kwargs


def content(embed):
    return json.dumps(embed.to_dict(), ensure_ascii=False)


class Rules(unittest.TestCase):
    def test_normalize(self):
        for raw in ("2abc123", "#2ABC123", "  #2abc123  "):
            self.assertEqual(normalize(raw), PLAYER)
        self.assertEqual(normalize("a"), "#A")
        self.assertEqual(normalize(" ab ", True), "#AB")

    def test_invalid_tags(self):
        for raw in ("", "#", "##2ABC123", "A B", "A/B", "A?B", "@here", "A" * 33):
            with self.assertRaises(UserError):
                normalize(raw)
        for raw in ("A", "A" * 16):
            with self.assertRaises(UserError):
                normalize(raw, True)

    def test_comparison_requires_two_different_tags(self):
        for args in (["x"], ["x", "#X"]):
            with self.assertRaises(UserError):
                Query.parse("comparer", args)

    def test_decisive_only(self):
        r = Results(**results(6, 4, 3, 5))
        self.assertEqual((r.total, r.decisive, r.winrate), (18, 10, 60))
        self.assertIsNone(Results(**results(0, 0, 1, 2)).winrate)
        self.assertEqual(Results(**results(0, 1)).winrate, 0)


class Commands(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.demo = Demo(total=6)
        store = Mock()
        store.read.side_effect = lambda guild: Policy(guild=guild, channels=[123], public=False)
        self.bot = Bot(Service(self.demo), SITE, store=store, public_mode=True)

    async def asyncTearDown(self):
        await self.bot.close()

    async def invoke(self, command, *args, guild=11):
        obj = interaction(guild)
        await self.bot.tree.get_command(command).callback(obj, *args)
        obj.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        self.assertEqual(output(obj)["allowed_mentions"].to_dict()["parse"], [])
        return output(obj)

    async def test_slash_registration_and_all_callbacks(self):
        self.assertEqual(self.bot.intents.value, discord.Intents(guilds=True).value)
        self.assertEqual({c.name for c in self.bot.tree.get_commands()}, set(EXAMPLES) | {"config"})
        for i, (name, tags) in enumerate(EXAMPLES.items()):
            with self.subTest(command=name):
                reply = await self.invoke(name, *(t[1:].lower() for t in tags), guild=i+1)
                embed = reply["embed"]
                self.assertIn(NAMES[name], embed.title)
                self.assertTrue(embed.url.startswith(SITE))
                self.assertNotIn("FICTIVES", content(embed))
                for tag in tags:
                    self.assertIn(tag, content(embed))

    async def test_correct_links_period_and_data(self):
        profile = (await self.invoke("profil", PLAYER))["embed"]
        self.assertEqual(profile.url, SITE + "/joueurs/2ABC123")
        self.assertIn("45 600", profile.description)
        stats = content((await self.invoke("stats", PLAYER))["embed"])
        for value in ("70,0 %", "20/12/2026", "26/12/2026", "Jessie", "75,0 %", "14 V", "6 D"):
            self.assertIn(value, stats)
        ranked = (await self.invoke("ranked", PLAYER))["embed"]
        self.assertTrue(ranked.url.endswith("/ranked"))
        self.assertIn("+120", content(ranked))
        recap = (await self.invoke("recap", PLAYER))["embed"]
        self.assertIn("semaine=2026-12-14", recap.url)
        self.assertIn("+78", content(recap))

    async def test_errors_and_empty_history(self):
        for cmd, arg, expected in (("profil", "ZZZ", "Joueur introuvable"),
                                   ("club", "ZZZ", "Club introuvable"),
                                   ("profil", "@here", "Tag invalide"),
                                   ("historique", OTHER, "Aucune partie"),
                                   ("stats", OTHER, "Bilan indisponible")):
            reply = await self.invoke(cmd, arg)
            self.assertIn(expected, reply["embed"].description)
            self.assertNotIn("@here", content(reply["embed"]))
            self.assertIsNone(reply.get("view"))

    async def test_placement_never_becomes_a_win(self):
        embed = (await self.invoke("historique", PLAYER))["embed"]
        self.assertIn("Résultat inconnu · place 3", embed.fields[2].name)

    async def test_navigation_and_isolation(self):
        view = (await self.invoke("historique", PLAYER))["view"]
        self.assertIsInstance(view, Pager)
        self.assertTrue(view.previous.disabled)
        for obj in (interaction(12), interaction(user=23)):
            self.assertFalse(await view.interaction_check(obj))
            obj.response.send_message.assert_awaited_once()
        obj = interaction()
        self.assertTrue(await view.interaction_check(obj))
        await view.next_page.callback(obj)
        obj.response.defer.assert_awaited_once()
        second = output(obj)
        self.assertEqual(len(second["embed"].fields), 1)
        self.assertIn("Page 2/2", second["embed"].footer.text)
        self.assertTrue(second["view"].next_page.disabled)
        await second["view"].previous.callback(obj)
        self.assertIn("Page 1/2", output(obj)["embed"].footer.text)

    async def test_withdrawal_between_pages_clears_message(self):
        view = (await self.invoke("historique", PLAYER))["view"]
        self.demo.withdrawn.add(PLAYER)
        obj = interaction()
        await view.next_page.callback(obj)
        self.assertIsNone(output(obj)["view"])
        self.assertNotIn(PLAYER, content(output(obj)["embed"]))
        self.assertIn("introuvable", output(obj)["embed"].description)

    async def test_withdrawal_in_club_reloads_and_clamps_page(self):
        view = (await self.invoke("classement", CLUB))["view"]
        self.demo.withdrawn.add(PLAYER)
        obj = interaction()
        await view.next_page.callback(obj)
        self.assertIsNone(output(obj)["view"])
        board = content(output(obj)["embed"])
        self.assertNotIn(PLAYER, board)
        self.assertIn("Orion", board)

    async def test_fail_closed_when_api_drops_on_click(self):
        view = (await self.invoke("classement", CLUB))["view"]
        self.demo.read = AsyncMock(side_effect=Unavailable)
        obj = interaction()
        await view.next_page.callback(obj)
        self.assertNotIn(PLAYER, content(output(obj)["embed"]))
        self.assertIsNone(output(obj)["view"])

    async def test_no_dm_or_other_test_guild(self):
        self.bot.public_mode = False
        self.bot.guild = 99
        for guild in (None, 42):
            self.assertIn("indisponible", (await self.invoke("profil", PLAYER, guild=guild))["embed"].description)

    async def test_unavailable_vs_zero(self):
        self.demo.read = AsyncMock(return_value=b'{"visibility":"public","tag":"#2ABC123","trophies":0}')
        reply = await self.invoke("profil", PLAYER)
        self.assertIn("**0**", reply["embed"].description)
        self.assertIn("Record —", reply["embed"].description)
        self.assertIn("Relevé · —", reply["embed"].footer.text)

    async def test_untrusted_markup(self):
        payload = self.demo.payload("profil", (PLAYER,))
        payload["name"] = "**clic** <#1234> https://example.invalid"
        self.demo.read = AsyncMock(return_value=json.dumps(payload).encode())
        title = (await self.invoke("profil", PLAYER))["embed"].title
        self.assertNotIn("<#", title)
        self.assertNotIn("https:", title)
        self.assertNotIn("**clic", title)

    async def test_discord_limits_even_with_long_labels(self):
        def expand(obj):
            if isinstance(obj, dict):
                return {k: "💛" * 128 if k in {"name", "club", "map", "mode", "rank", "brawler"}
                        else expand(v) for k, v in obj.items()}
            return [expand(v) for v in obj] if isinstance(obj, list) else obj

        def size(s):
            return len((s or "").encode("utf-16-le")) // 2

        for cmd, tags in EXAMPLES.items():
            data = None
            if tags:
                values = expand(self.demo.payload(cmd, tags))
                if cmd == "historique":
                    values["battles"] = values["battles"][:1] * 5
                source = Mock(read=AsyncMock(return_value=json.dumps(values).encode()))
                data = await fetch(source, cmd, tags)
            for page in range(pages(data)):
                embed = render(cmd, data, SITE, page, demo=True)
                self.assertIn("FICTIVES", embed.author.name)
                self.assertLessEqual(size(embed.title), 256)
                self.assertLessEqual(size(embed.description), 4096)
                self.assertLessEqual(len(embed.fields), 25)
                for f in embed.fields:
                    self.assertLessEqual(size(f.name), 256)
                    self.assertLessEqual(size(f.value), 1024)
                self.assertLessEqual(size(embed.title) + size(embed.description) + size(embed.author.name)
                                     + size(embed.footer.text) + sum(size(f.name) + size(f.value)
                                                                     for f in embed.fields), 6000)


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_withdrawal_after_success_all_player_queries(self):
        for cmd, tags in EXAMPLES.items():
            if PLAYER not in tags:
                continue
            demo = Demo()
            service = Service(demo)
            query = Query.parse(cmd, tags)
            await service.execute(1, 1, query)
            demo.withdrawn.add(PLAYER)
            with self.assertRaisesRegex(UserError, "introuvable"):
                await service.execute(1, 1, query)

    async def test_negative_cache_scope_and_expiry(self):
        now = [0]
        source = Mock(read=AsyncMock(side_effect=Missing))
        service = Service(source, lambda: now[0])
        query = Query.parse("profil", [PLAYER])
        for guild in [1, 1, 2]:
            with self.assertRaises(UserError):
                await service.execute(guild, 1, query)
        self.assertEqual(source.read.await_count, 2)
        now[0] = 15
        with self.assertRaises(UserError):
            await service.execute(1, 1, query)
        self.assertEqual(source.read.await_count, 3)

    async def test_user_limit_scope_and_reset(self):
        now = [0]
        service = Service(Demo(), lambda: now[0])
        query = Query.parse("profil", [PLAYER])
        for _ in range(6):
            await service.execute(1, 1, query)
        with self.assertRaisesRegex(UserError, "Trop de demandes"):
            await service.execute(1, 1, query)
        await service.execute(2, 1, query)
        await service.execute(1, 2, query)
        now[0] = 10
        await service.execute(1, 1, query)

    async def test_guild_limit(self):
        service = Service(Demo(), lambda: 0)
        for user in range(40):
            service.limit(1, user)
        with self.assertRaises(UserError):
            service.limit(1, 41)
        service.limit(2, 41)
