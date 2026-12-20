"""Comparaison FastAPI sur archives synthétiques. Voir README pour les commandes."""
import json
import math
import os
import re
import sqlite3
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

import httpx
import pytest

from app.battle_archive import save_battles
from app.brawler_catalog import brawler_catalog
from app.clubs import snapshot
from app.sqlite_backup import CLUB_SCHEMA
from render import TAG, MODES
from test_account_pages import _enter, _set_primary
from test_clubs import sample


def populate(path, now, picks, size):
    for start in range(0, size, 1000):
        batch = []
        for i in range(start, min(start + 1000, size)):
            mode, arena = MODES[i % len(MODES)]
            pick = picks[i % len(picks)]
            battle = dict(type="soloRanked" if i % 4 == 0 else "ranked", mode=mode,
                          result="defeat" if i % 3 == 0 else "victory",
                          teams=[[dict(tag=TAG, brawler=dict(id=pick["id"], name=pick["name"]))]])
            if i % 4:
                battle["trophyChange"] = -6 if i % 3 == 0 else 8
            batch.append(dict(battleTime=(now - timedelta(minutes=15*(i+1))).isoformat(),
                              event=dict(mode=mode, map=arena), battle=battle))
        assert save_battles(path, TAG, batch) == start + len(batch)


@pytest.mark.parametrize("size", [-1, 0, 1000, 10000, 50000, "club"])
def test_bench(client_factory, archive_path, monkeypatch, size):
    now = datetime.now(timezone.utc)
    picks = [dict(id=int(key), name=row["name_api"], power=11, trophies=450,
                  prestigeLevel=1, gadgets=[], starPowers=[], hyperCharges=[])
             for key, row in brawler_catalog().items()]
    profile = dict(tag=TAG, name="Orion", trophies=450*len(picks), brawlers=picks)
    club = sample(30)
    club["members"][0]["tag"] = TAG
    if size == -1:
        profile = dict(tag=TAG, name="Orion", brawlers=[])
    if size == "club":
        with sqlite3.connect(archive_path) as db:
            for sql in CLUB_SCHEMA.values():
                db.execute(sql)
            for age in range(20, 0, -1):
                snapshot(db, club, now-timedelta(hours=age))
        for m in club["members"][1:15]:
            save_battles(archive_path, m["tag"], [dict(battleTime=now.isoformat(), battle=dict(type="ranked"))])
        populate(archive_path, now, picks, 1000)
    elif size > 0:
        populate(archive_path, now, picks, size)

    def reply(request):
        path = request.url.path
        data = club if "/clubs/" in path else {"items": []} if path.endswith("/battlelog") else profile
        return httpx.Response(200, json=data)

    client, calls = client_factory(reply)
    _enter(client, "Orion")
    _set_primary(client, "/joueurs/2ABC123")
    paths = ["/tableau-de-bord"]
    if size == "club":
        paths = ["/clubs/ABC"]
    elif size == 0:
        paths.append("/brawlers")
    elif size > 0:
        paths += ["/ranked", "/modes", "/cartes"]
    connect = sqlite3.connect
    queries = []

    def traced(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(lambda sql: queries.append(1))
        return db

    for url in paths:
        def run():
            start = time.perf_counter()
            response = client.get(url)
            assert response.status_code == 200
            return (time.perf_counter() - start)*1000, response

        run()
        run()
        before = len(calls)
        durations = [run()[0] for _ in range(12)]
        with monkeypatch.context() as patch:
            queries.clear()
            patch.setattr(sqlite3, "connect", traced)
            _, page = run()
            sql = len(queries)
        tracemalloc.start()
        run()
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        concurrent = None
        if url == "/tableau-de-bord" or size == "club":
            with ThreadPoolExecutor(4) as pool:
                concurrent = round(max(pool.map(lambda _: run()[0], range(4))), 1)
        svg = re.findall(rb"<svg\b.*?</svg>", page.content, re.S)
        row = dict(size=size, path=url, median=round(median(durations), 1),
                   p95=round(sorted(durations)[math.ceil(.95*len(durations))-1], 1),
                   html=len(page.content), svg=len(svg), svg_bytes=sum(map(len, svg)), sql=sql,
                   api=len(calls)-before, peak_kib=round(peak/1024), four_max=concurrent)
        print("BENCH", row, flush=True)
        with Path(os.environ["UX_RESULTS"]).open("a", encoding="utf-8") as file:
            file.write(json.dumps(row)+"\n")
