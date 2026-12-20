"""Rendus locaux isolés via les fixtures de tests, sans démarrer le collecteur."""
import json
import random
import re
import sqlite3
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.account_prestige_trophies import CREATE_PRESTIGE_POINTS, prestige_trophy_total
from app.battle_archive import save_battles
from app.brawler_catalog import brawler_catalog
from app.equipment_catalog import EQUIPMENT_CATALOG_PATH
from app.trophy_history import SCHEMA
from test_account_pages import _enter, _set_primary
from test_clubs import sample

TAG = "#2ABC123"
MODES = [
    ("brawlBall", "Stade Super"), ("heist", "Zone sûre"), ("bounty", "Étoile filante"),
    ("knockout", "Ravin du bras de fer"), ("hotZone", "Cercle de feu")
]


def seed(path, profile, now, rich):
    rng = random.Random(217)
    picks = profile["brawlers"][:5]
    games = []
    for day in range(30 if rich else 1):
        for index in range(rng.randint(15, 27) if rich else 6):
            mode, arena = MODES[index % 5]
            pick = picks[(index + day) % len(picks)]
            won = rng.random() < (.74, .52, .66, .32, .68)[index % 5]
            ranked = index != 5 and (index + day) % 4 == 0
            battle = dict(type="soloRanked" if ranked else "ranked", mode=mode,
                          teams=[[dict(tag=TAG, name=profile["name"], brawler=pick)]])
            if not ranked:
                battle["trophyChange"] = 8 if won else -6
            if (rich and index != 6) or index < 2:
                battle["result"] = "victory" if won else "defeat"
            if index == 3:
                battle["result"] = "draw"
            if index == 5:
                battle.update(mode="soloShowdown", rank=1)
                battle.pop("result", None)
                mode, arena = "soloShowdown", "Lacs acides"
            at = now - timedelta(days=day, minutes=5 + index * 6)
            games.append(dict(battleTime=at.strftime("%Y%m%dT%H%M%S.000Z"), battle=battle,
                              event=dict(mode=mode, map=arena, id=15_000_001 + index % 5)))
    save_battles(path, TAG, games)
    total, prestige = profile["trophies"], prestige_trophy_total(profile)
    dates = range(1, 90) if rich else [4, 17, 18]
    entries = []
    for day in dates:
        total -= rng.randint(-58, 158)
        if prestige is not None:
            prestige -= rng.randint(-12, 27)
        entries.append(((now - timedelta(days=day) + timedelta(seconds=30)).isoformat(timespec="microseconds"),
                        total, prestige))
    with sqlite3.connect(path) as db:
        for query in (*SCHEMA, CREATE_PRESTIGE_POINTS):
            db.execute(query)
        for date, value, points in reversed(entries):
            db.execute("INSERT INTO account_trophy_points(player_tag,recorded_at,trophies) VALUES(?,?,?)",
                       (TAG, date, value))
            db.execute("INSERT INTO account_prestige_trophy_points_v2 VALUES(?,?,?)",
                       (TAG, date, points if rich else None))
        if rich:
            for pick, gain in zip(picks, [157, 125, 86, 47, 21]):
                db.execute("""INSERT INTO brawler_trophy_points
                    (player_tag,brawler_id,brawler_name,recorded_at,trophies,prestige) VALUES(?,?,?,?,?,?)""",
                    (TAG, pick["id"], pick["name"], entries[7][0], pick["trophies"] - gain, pick["prestigeLevel"]))
    return {"items": games[:5]}


@pytest.mark.parametrize("kind", ["rich", "partial", "single", "empty"])
def test_render(kind, client_factory, archive_path):
    now = datetime.now(timezone.utc)
    catalog = brawler_catalog()
    keys = [16000011, 16000001, 16000005, 16000023, 16000000]
    keys += [int(key) for key in catalog if int(key) not in keys][:75]
    players = [dict(id=key, name=catalog[str(key)]["name_api"], prestigeLevel=1 if i < 5 else 0,
                    trophies=780 - i * 29 if i < 5 else 305 + i * 7, gadgets=[], starPowers=[], hyperCharges=[])
               for i, key in enumerate(keys)]
    profile = dict(tag=TAG, name="Orion", trophies=sum(p["trophies"] for p in players),
                   brawlers=players, icon=dict(id=28000014), club={})
    if kind == "rich":
        profile.update(rankedRankName="Masters I", rankedElo=9312, club=dict(tag="#ABC", name="Orage"))
    if kind == "partial":
        profile["rankedRankName"] = "Masters I"
        for p in players:
            p.pop("prestigeLevel")
    if kind == "empty":
        profile = dict(tag=TAG, name="Orion", club={})
    log = {"items": []}
    if kind in ("rich", "partial"):
        log = seed(archive_path, profile, now, kind == "rich")
    if kind == "rich":
        equipment = json.loads(EQUIPMENT_CATALOG_PATH.read_text(encoding="utf-8"))["brawlers"]
        for i, player in enumerate(players):
            items = equipment[str(player["id"])]
            for field, key, count in (("gadgets", "gadgets", 2 if i < 36 else 1),
                                      ("starPowers", "star_powers", 2 if i < 14 else 1),
                                      ("hyperCharges", "hypercharges", int(i < 27))):
                player[field] = [{"id": number} for number in items[key][:count]]

    def reply(request):
        if "/clubs/" in request.url.path:
            return httpx.Response(200, json=dict(sample(), badgeId=8000000))
        return httpx.Response(200, json=log if request.url.path.endswith("/battlelog") else profile)

    client, calls = client_factory(reply)

    def save(name, page):
        assert page.status_code == 200
        clean = re.sub(r'name="csrf_token" value="[^"]+"', 'name="csrf_token" value=""', page.text)
        Path(".pytest_cache").mkdir(exist_ok=True)
        Path(f".pytest_cache/board-{name}.html").write_text(clean, encoding="utf-8")

    if kind == "rich":
        save("home", client.get("/"))
        client.get("/clubs/ABC")
    _enter(client, "Orion")
    if kind == "empty":
        save("start", client.get("/tableau-de-bord"))
    _set_primary(client, "/joueurs/2ABC123")
    save(kind, client.get("/tableau-de-bord"))
    if kind == "rich":
        before = len(calls)
        values = []
        for i in range(22):
            start = time.perf_counter()
            page = client.get("/tableau-de-bord")
            assert page.status_code == 200
            if i >= 2:
                values.append(1000 * (time.perf_counter() - start))
        assert len(calls) == before
        print("Médiane (ms)", round(statistics.median(values), 2), "HTML", len(page.content))
