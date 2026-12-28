"""Offline benchmark. Run with the bot's interpreter and psutil installed."""

import asyncio
import sys
import time

import psutil

from bstracker.commands import Bot
from bstracker.demo import Demo, PLAYER
from bstracker.models import SCHEMAS
from bstracker.service import Query, Service, UserError


async def measure():
    proc = psutil.Process()
    async with Bot(Service(Demo()), "https://bstracker.fr") as bot:
        query = Query.parse("profil-complet", [PLAYER])
        if "--snapshot" in sys.argv:
            data = SCHEMAS[query.command].model_validate_json(sys.stdin.buffer.readline(1048577))
            print("ready", flush=True)
            assert sys.stdin.buffer.readline().strip() == b"go"
            counts = (2,)
        else:
            data = await bot.service.execute(1, 1, query)
            counts = (1, 2, 3)
        for count in counts:
            rss = peak = proc.memory_info().rss
            start, cpu = time.perf_counter(), time.process_time()
            jobs = asyncio.gather(*(bot.renderer.create(query, data, demo=True)
                                    for _ in range(count)), return_exceptions=True)
            while not jobs.done():
                peak = max(peak, proc.memory_info().rss)
                await asyncio.sleep(.005)
            results = await jobs
            for result in results[:2]:
                assert isinstance(result, list) and all(img.startswith(b"\x89PNG") for img in result), result
            if count == 3:
                assert isinstance(results[-1], UserError)
            print(count, "ms/cpu", round(1000 * (time.perf_counter() - start)),
                  round(1000 * (time.process_time() - cpu)), "MiB", round(rss / 2**20), round(peak / 2**20),
                  "PNG", [len(r) if isinstance(r, list) else "busy" for r in results])


if __name__ == "__main__":
    asyncio.run(measure())
