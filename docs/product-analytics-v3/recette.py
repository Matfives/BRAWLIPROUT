"""Recette sur archives synthétiques, à lancer avec les fixtures de tests/conftest.py."""
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

import pytest

from app.battle_archive import save_battles
from app.play_sessions import report, KEY
from app.ranked_history import RANKED_SCHEMA, save_ranked_profile
from test_account_pages import _enter, _reply, _set_primary

TAG = "#MATHIS"


def sample(start, i):
    session, pos = divmod(i, 12)
    mode, arena = [("brawlBall", "Stade étoile"), ("gemGrab", "Mine rocheuse"),
                   ("knockout", "Belle étoile")][(pos // 6 + session) % 3]
    hero = ["COLT", "SHELLY", "PIPER"][(session + pos // 6) % 3]
    ranked = session % 3 == 1 or (session % 3 == 2 and pos >= 6)
    result = "VDVVVNDVVD?V"[(pos + session) % 12]
    if session % 4 == 1 and pos % 3 == 0:
        result = "D"
    battle = dict(type="soloRanked" if ranked else "ranked", mode=mode,
                  result=dict(V="victory", D="defeat", N="draw").get(result),
                  teams=[[dict(tag=TAG, brawler=dict(name=hero)), dict(tag="#8JADE", name="Jade")]])
    if not ranked:
        battle["trophyChange"] = {"V": 8, "D": -6, "N": 0, "?": 0 if session % 2 else None}[result]
    return dict(battleTime=(start + timedelta(minutes=session*90 + pos*4)).isoformat(),
                event=dict(mode=mode, map=arena, id=15000001), battle=battle)


def test_views(client_factory, archive_path):
    out = Path(os.environ["V3_OUT"])
    out.mkdir(exist_ok=True, parents=True)
    client, calls = client_factory(_reply)
    _enter(client, "Orion")
    _set_primary(client, "/joueurs/MATHIS")
    # Séparer les données initiales de la fixture du scénario de capture.
    with sqlite3.connect(archive_path) as db:
        db.execute("DELETE FROM battles WHERE player_tag=?", (TAG,))
    start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(hours=25)
    save_battles(archive_path, TAG, [sample(start, i) for i in range(16*12)])
    for i in range(16):
        for offset in (-4, 48):
            save_ranked_profile(archive_path, TAG, dict(rankedSeasonId=3, rankedElo=7200+i*35+offset),
                                start + timedelta(minutes=i*90 + offset))
    url = "/sessions-jeu"
    first, second = [(start + timedelta(minutes=i*90)).strftime(KEY) for i in (15, 13)]
    pages = {"liste": url, "detail": url+"/"+first, "classe": url+"/"+second,
             "duel": url+"/"+first+"?compare="+second, "choix": url+"?pick="+first,
             "bord": "/tableau-de-bord"}
    for name, route in pages.items():
        response = client.get(route)
        assert response.status_code == 200
        (out/(name+".html")).write_bytes(response.content)
        if name in ("detail", "classe"):
            response = client.get(route+"/resume")
            assert response.status_code == 200
            (out/(name+".json")).write_bytes(response.content)


@pytest.mark.parametrize("size", [1000, 10000, 50000])
def test_volume(archive_path, size, monkeypatch):
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=((size-1)//12+1)*90)
    for begin in range(0, size, 1000):
        save_battles(archive_path, TAG, [sample(start,i) for i in range(begin, begin+1000)])
    # Deux relevés par session dans la base temporaire, avec rupture de saison.
    with sqlite3.connect(archive_path) as db:
        db.execute(RANKED_SCHEMA)
        rows = []
        for i in range((size + 11) // 12):
            for offset in (-4, 48):
                stamp = (start + timedelta(minutes=i*90 + offset)).isoformat(timespec="microseconds")
                rows.append((TAG, stamp, stamp, "", 5000 + i % 200 + offset, 1 + i // 500))
        db.executemany("INSERT INTO ranked_profile_points VALUES (?,?,?,?,?,?)", rows)
    recent = (start + timedelta(minutes=((size-1)//12)*90)).strftime(KEY)
    from app import play_sessions
    real = play_sessions.open_read_only
    queries = []
    def traced(path):
        db = real(path)
        db.set_trace_callback(lambda q: queries.append(q.split()[0]))
        return db
    monkeypatch.setattr(play_sessions, "open_read_only", traced)
    for label, kwargs in [("all", dict(days=0)), ("30d", dict(days=30)), ("detail", dict(keys=[recent])),
                          ("compare", dict(keys=[recent, start.strftime(KEY)]))]:
        durations = []
        for _ in range(6):
            queries.clear()
            t = time.perf_counter()
            result = report(archive_path, TAG, now=now, **kwargs)
            durations.append((time.perf_counter()-t)*1000)
            if label == "all":
                assert result["trends"]["total"].total == size
            if label == "compare":
                assert len(result["details"]) == 2
            assert queries.count("SELECT") == (3 if label == "detail" else 4)
        print("V3", size, label, round(median(durations[1:]), 1), round(max(durations[1:]),1),
              queries.count("SELECT"), flush=True)
