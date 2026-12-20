"""Pages issues des routes réelles, sur une base temporaire et un transport simulé."""
import json
import os
import re
import sqlite3
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.brawler_catalog import brawler_catalog
from app.clubs import snapshot
from app.equipment_catalog import EQUIPMENT_CATALOG_PATH
from app.ranked_history import save_ranked_profile
from app.weekly import monday
from render import TAG, seed
from test_account_pages import _csrf, _enter, _set_primary
from test_clubs import sample

OUT = Path(".pytest_cache/screens")


def squad(age):
    data = sample(10)
    data.update(badgeId=8000000, requiredTrophies=34000, description="Compétition · Ligue francophone")
    for i, member in enumerate(data["members"]):
        member["name"] = "Orion Lyra Vega Tycho Nova Polaris Rigel Atlas Deneb Iris".split()[i]
        member["trophies"] = 48535 - i*948 - age*(22-i*4) + (age % 3)*28
        member["icon"] = {"id": 28000014}
        if i == 0:
            member["tag"] = TAG
    if age > 4:
        data["members"][-1].update(name="Altair", tag="#OLD")
    data["trophies"] = sum(m["trophies"] for m in data["members"])
    return data


@pytest.mark.parametrize("kind", ["rich", "partial", "empty"])
def test_screens(kind, client_factory, archive_path):
    now = datetime.now(timezone.utc)
    rich = kind == "rich"
    items = json.loads(EQUIPMENT_CATALOG_PATH.read_text(encoding="utf-8"))["brawlers"]
    catalog = brawler_catalog()
    keys = [16000011, 16000001, 16000005, 16000023, 16000000]
    keys += [int(key) for key in catalog if int(key) not in keys][:75]
    players = []
    for i, key in enumerate(keys if rich else keys[:5] if kind == "partial" else []):
        row = dict(id=key, name=catalog[str(key)]["name_api"], power=11-i%5,
                   trophies=780-i*29 if i<5 else 305+i*7, currentWinStreak=i%6, maxWinStreak=13+i%8)
        if rich:
            row.update(prestigeLevel=int(i<5))
            for field, column, n in [("gadgets","gadgets",2 if i<36 else 1),
                                     ("starPowers","star_powers",2 if i<14 else 1),
                                     ("hyperCharges","hypercharges",int(i<27))]:
                row[field] = [{"id": number} for number in items[str(key)][column][:n]]
        players.append(row)
    profile = dict(tag=TAG, name="Orion", brawlers=players, club={})
    log = {"items": []}
    if players:
        profile.update(trophies=sum(p["trophies"] for p in players), icon={"id":28000014},
                       rankedRankName="Masters I")
        log = seed(archive_path, profile, now, rich)
    if rich:
        profile.update(rankedElo=9312, club=dict(tag="#ABC", name="Orage"))
        for age in range(20,0,-1):
            save_ranked_profile(archive_path, TAG, dict(profile, rankedElo=9312-28*age+age%3*51),
                                now-timedelta(days=age))
        games = []
        for i in range(12):
            battle = dict(type="ranked", mode="duoShowdown", trophyChange=4-i%7, rank=1+i%5,
                          teams=[[dict(tag=TAG, brawler=players[i%3])]])
            games.append(dict(battleTime=(now-timedelta(hours=4+i)).isoformat(), battle=battle,
                              event=dict(mode="duoShowdown", map="Skull Creek", id=15000945)))
        save_battles(archive_path, TAG, games)

    def reply(request):
        if request.url.path.endswith("/#8VEGA"):
            return httpx.Response(200, json=dict(profile, tag="#8VEGA", name="Vega", club={}))
        if request.url.path.endswith("/#8VEGA/battlelog"):
            return httpx.Response(200, json={"items":[]})
        if "/clubs/" in request.url.path:
            return httpx.Response(200, json=squad(0) if rich else sample(2 if players else 0))
        return httpx.Response(200, json=log if request.url.path.endswith("/battlelog") else profile)

    client, calls = client_factory(reply)
    OUT.mkdir(exist_ok=True, parents=True)

    def save(name, url):
        response = client.get(url)
        assert response.status_code == 200, (name, response.status_code)
        body = re.sub(r'name="csrf_token" value="[^"]+"', 'name="csrf_token" value=""', response.text)
        (OUT/f"{kind}-{name}.html").write_text(body, encoding="utf-8")
        for src in set(re.findall(r'src="(/(?:cartes/apercu|skins/illustration)/\d+.webp)"',body)):
            image = client.get(src)
            assert image.status_code == 200
            (OUT/Path(src).name).write_bytes(image.content)

    if rich:
        save("login","/connexion")
        save("register","/inscription")
    _enter(client,"Orion")
    _set_primary(client,"/joueurs/2ABC123")
    csrf = _csrf(client.get("/"))
    if rich:
        for i in keys[:3]:
            response = client.post(f"/objectifs/{i}", data=dict(csrf_token=csrf,player_tag=TAG,target_prestige="2"),
                                   follow_redirects=False)
            assert response.status_code == 303
        assert client.post("/joueurs/2ABC123/favori", data=dict(action="add",csrf_token=csrf),
                           follow_redirects=False).status_code == 303
        assert client.post("/clubs/ABC", data=dict(action="follow", csrf_token=csrf),
                           follow_redirects=False).status_code == 303
        with sqlite3.connect(archive_path) as db:
            for age in range(19,-1,-1):
                snapshot(db,squad(age),now-timedelta(days=age,minutes=1))

    paths = dict(profile="/joueurs/2ABC123", trophies="/trophees?period=30", prestige="/trophees?series=prestige",
                 ranked="/ranked", club="/clubs/ABC", roster="/brawlers", modes="/modes", maps="/cartes",
                 recap="/recaps?tag=2ABC123", goals="/objectifs", favorites="/")
    if kind=="partial":
        paths["current"] = "/recaps?tag=2ABC123&semaine=" + monday(now).isoformat()
    if players:
        paths["detail"] = "/brawlers/16000011?period=30"
    if rich:
        paths.update(dashboard="/tableau-de-bord", settings="/parametres", skins="/skins?brawler=16000001",
                     mode="/modes/showdown", map="/modes/showdown/carte?map=Skull+Creek",
                     rc="/recaps?tag=2ABC123&type_bilan=classe", team="/recaps?tag=ABC&type_bilan=club",
                     filtered="/ranked?mode=brawlBall", clubs="/clubs")
    for key, route in paths.items():
        save(key,route)
    if rich:
        save("visitor", "/joueurs/8VEGA")
        set_admin(archive_path,"Orion",enabled=True)
        save("admin","/admin")
        save("users","/admin/utilisateurs")
        if os.getenv("UX_BENCH"):
            start_calls = len(calls)
            for name in ("profile","trophies","ranked","club","roster","modes","recap","goals"):
                durations = []
                for i in range(9):
                    start = time.perf_counter()
                    page = client.get(paths[name])
                    assert page.status_code == 200
                    if i >= 2:
                        durations.append(1000*(time.perf_counter()-start))
                print(name, round(statistics.median(durations),2), len(page.content))
            print("API",len(calls)-start_calls)
