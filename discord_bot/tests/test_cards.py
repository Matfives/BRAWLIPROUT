import asyncio
import threading
import unittest
from datetime import UTC, datetime, timedelta
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from bstracker.canvas import clean, reduce_points
from bstracker.cards import MAX_IMAGE, MAX_REPORT, Renderer, leaders
from bstracker.demo import OTHER, PLAYER, Demo
from bstracker.models import Point, Trend
from bstracker.render import render
from bstracker.service import Query, Service, UserError
from test_bot import EXAMPLES, SITE, content


class Charts(unittest.TestCase):
    def test_decimation_keeps_extrema_and_gaps(self):
        start = datetime(2015, 1, 1, tzinfo=UTC)
        points = [Point(at=start+timedelta(days=i), value=1000+i%20, break_before=i == 1555)
                  for i in range(4000)]
        points[888].value = 10
        points[2888].value = 100000
        short = reduce_points(points)
        self.assertLess(len(short), 250)
        self.assertEqual((short[0], short[-1]), (points[0], points[-1]))
        self.assertIn(points[1554], short)
        self.assertIn(points[1555], short)
        self.assertIn(points[888], short)
        self.assertIn(points[2888], short)
        self.assertEqual(sorted(p.at for p in short), [p.at for p in short])
        self.assertTrue(set(p.at for p in short) <= set(p.at for p in points))

    def test_reject_duplicate_observation(self):
        p = Point(at=datetime(2026, 1, 1, tzinfo=UTC), value=0)
        with self.assertRaises(ValueError):
            Trend(elo=[p, p])

    def test_normalize_unicode(self):
        self.assertEqual(clean("E\u0301clipse\u202e"), "Éclipse")
        self.assertNotIn("\u200b", clean("A\u200bB"))


class Images(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = Renderer()
        self.addCleanup(self.engine.close)

    async def test_real_png_for_every_card(self):
        for command, args in EXAMPLES.items():
            with self.subTest(command=command):
                query = Query.parse(command, args)
                data = await Service(Demo()).execute(1, 1, query)
                images = await self.engine.create(query, data)
                count = 0 if command in ("aide", "historique") else 5 if command == "profil-complet" else 1
                self.assertEqual(len(images), count)
                self.assertLess(sum(map(len, images)), MAX_REPORT)
                for blob in images:
                    self.assertLess(len(blob), MAX_IMAGE)
                    with Image.open(BytesIO(blob)) as img:
                        self.assertEqual(img.format, "PNG")
                        self.assertEqual(img.size, (1080, 1080))
                        img.verify()

    async def test_sort_and_exclude_tiny_samples(self):
        q = Query.parse("brawlers", [PLAYER])
        data = await Service(Demo()).execute(1, 1, q)
        for sort, name in [("trophees", "Jessie"), ("progression", "Poco"),
                           ("taux", "Spike"), ("parties", "Jessie")]:
            rows = leaders(data.fighters, sort)
            self.assertEqual(rows[0][0].name, name)
            if sort == "taux":
                self.assertNotIn("Shelly", [r.name for r, _ in rows])

    async def test_determinism_and_fiction_marker(self):
        q = Query.parse("profil", [PLAYER])
        data = await Service(Demo()).execute(1, 1, q)
        first = await self.engine.create(q, data)
        self.assertEqual(first, await self.engine.create(q, data))
        self.assertNotEqual(first, await self.engine.create(q, data, demo=True))

    async def test_long_unicode_and_missing(self):
        q = Query.parse("profil", [PLAYER])
        data = await Service(Demo()).execute(1, 1, q)
        data.name = "Équipe • 中文 🚀" * 8
        data.avatar_id = 99999
        data.club = "W" * 128
        data.elo = 0
        self.assertEqual(len(await self.engine.create(q, data)), 1)
        for cmd in ("profil-complet", "progression", "stats", "ranked", "brawlers", "recap"):
            q = Query.parse(cmd, [OTHER])
            data = await Service(Demo()).execute(1, 1, q)
            self.assertTrue(await self.engine.create(q, data))
            self.assertIn("Active ton suivi", content(render(cmd, data, SITE)))

    async def test_maximum_series_and_json_budget(self):
        q = Query.parse("profil-complet", [PLAYER])
        data = await Service(Demo()).execute(1, 1, q)
        points = [Point(at=datetime(2015, 1, 1, tzinfo=UTC)+timedelta(days=i), value=40000+i)
                  for i in range(4000)]
        data.trend = Trend(elo=points, trophies=points, prestige=points)
        self.assertLess(len(data.model_dump_json().encode()), 1048576)
        self.assertEqual(len(await self.engine.create(q, data)), 5)

    async def test_timeout_keeps_slot_until_worker_finishes(self):
        block = threading.Event()
        engine = Renderer(workers=1, timeout=.03)
        self.addCleanup(engine.close)
        try:
            with patch("bstracker.cards.render_cards", side_effect=lambda *a: block.wait(1)):
                with self.assertRaises(UserError):
                    await engine.create(None, None)
                with self.assertRaisesRegex(UserError, "occupé"):
                    await engine.create(None, None)
        finally:
            block.set()
        for _ in range(100):
            if engine.free:
                break
            await asyncio.sleep(.01)
        self.assertEqual(engine.free, 1)

    async def test_generation_error(self):
        with patch("bstracker.cards.render_cards", side_effect=ValueError("private")):
            with self.assertRaises(UserError) as error:
                await self.engine.create(None, None)
            self.assertNotIn("private", str(error.exception))

    async def test_reject_oversized_images(self):
        for files in [[bytes(MAX_IMAGE+1)], [bytes(MAX_IMAGE)]*4, [b"png"]*6]:
            with patch("bstracker.cards.render_cards", return_value=files):
                with self.assertRaises(UserError):
                    await self.engine.create(None, None)
