"""Recette synthétique, sans lecture des bases du site. Voir README.md."""

import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import pytest

from app import accounts, community_meta as meta, map_center, meta_score
from app.account_pages import SESSION_COOKIE
from app.battle_archive import save_battles
from app.map_previews import read_map_preview

EVENTS = [dict(mode=kind, id=15000000 + key, map=name) for kind, key, name in (
    ("gemGrab", 7, "Hard Rock Mine"), ("brawlBall", 24, "Backyard Bowl"),
    ("knockout", 367, "Goldarm Gulch"), ("heist", 19, "Safe Zone"),
    ("gemGrab", 8, "Crystal Arcade"), ("brawlBall", 118, "Pinball Dreams"),
    ("hotZone", 306, "Dueling Beetles"), ("bounty", 5, "Shooting Star"),
)]


def fixture(when, tag, event, hero, trophies, won):
    pick = dict(id=16000000+hero)
    if trophies is not None:
        pick["trophies"] = trophies
    team = [dict(tag=tag, brawler=pick), dict(tag="#A1"), dict(tag="#A2")]
    return dict(battleTime=when.isoformat(), event=event,
                battle=dict(type="ranked", mode=event["mode"], result="victory" if won else "defeat",
                            teams=[team, [dict(tag=f"#B{n}") for n in range(3)]]))


def setup(client_factory, archive_path, monkeypatch, now):
    monkeypatch.setenv("BRAWL_COMMUNITY_META_ENABLED", "1")
    client, calls = client_factory()
    token = accounts.create_account(archive_path, "OrionTest", "phrase-de-test-seulement")
    client.cookies.set(SESSION_COOKIE, token)
    assert accounts.save_primary_profile(archive_path, token, "#P0", "Orion")
    rotations = [dict(event=event, startTime=(now-timedelta(hours=2)).isoformat(),
                      endTime=(now+timedelta(minutes=48+45*i)).isoformat()) for i, event in enumerate(EVENTS[:4])]
    map_center.save_cache(map_center.cache_path(archive_path),
                          dict(rows=rotations, updated=int(now.timestamp()), retry=0))
    return client, calls


@pytest.mark.parametrize("volume", [17000, 50000, 100000])
def test_load(volume, client_factory, archive_path, monkeypatch):
    now = datetime.now(timezone.utc)
    client, calls = setup(client_factory, archive_path, monkeypatch, now)
    rand = random.Random(420)
    for player in range(100):
        tag = f"#P{player}"
        entries = []
        for i in range(volume//100):
            when = now - timedelta(seconds=(i*100+player)*2500000//volume)
            entries.append(fixture(when, tag, rand.choice(EVENTS), rand.randrange(24),
                                   None if rand.random() < .08 else rand.randrange(5000), rand.random() < .53))
        save_battles(archive_path, tag, entries)
    start = perf_counter()
    snapshot = meta.cache.read(archive_path, now)
    print(volume, "cold s", round(perf_counter()-start, 3), "buckets", len(snapshot.buckets))
    assert meta.report(snapshot, "30")["games"] == volume
    for url in ("/community-meta?period=30", "/community-meta?mode=gemGrab&map=15000007", "/map-center"):
        elapsed = []
        for _ in range(15):
            start = perf_counter()
            response = client.get(url)
            elapsed.append(1000 * (perf_counter()-start))
            assert response.status_code == 200
        print(url, "median ms", round(median(elapsed), 2))
    assert not calls


def test_captures(client_factory, archive_path, monkeypatch):
    out = Path(os.environ["META_OUT"])
    out.mkdir(exist_ok=True, parents=True)
    now = datetime.now(timezone.utc)
    client, calls = setup(client_factory, archive_path, monkeypatch, now)
    rng = random.Random(911)
    offset = 0
    for player in range(12):
        tag = f"#P{player}"
        entries = []
        for place, heroes in enumerate([[7, 9, 2, 0, 3], [4, 1, 5, 6], [14, 8, 15, 2], [1, 3, 5, 12]]):
            for rank, hero in enumerate(heroes):
                for i in range([16, 11, 8, 4, 2][rank]):
                    offset += 1
                    arena = 5 if place == 1 and player > 0 else place
                    entries.append(fixture(now-timedelta(seconds=offset*20), tag, EVENTS[arena], hero,
                                           rng.randrange(4400), rng.random() < .72-.075*rank))
        save_battles(archive_path, tag, entries)
    for view, url in (("stats", "/community-meta"), ("center", "/map-center"),
                      ("detail", "/community-meta?mode=gemGrab&map=15000007"),
                      ("fallback", "/community-meta?mode=brawlBall&map=15000024"),
                      ("empty", "/community-meta?mode=absent"), ("visitor", "/community-meta")):
        if view == "visitor":
            client.cookies.clear()
        response = client.get(url)
        assert response.status_code == 200
        (out / f"{view}.html").write_text(response.text, encoding="utf-8")
    for event in EVENTS[:4]:
        (out / f"{event['id']}.webp").write_bytes(read_map_preview(event["id"]))
    assert not calls


# (nombre de décisions, victoires, trophées du journal) pour chacun des trois brawlers.
SCENARIOS = {
    "tiers": [[(80, 65, 500), (40, 10, 3000)], [(80, 40, 500), (40, 33, 3000)], [(100, 60, 1200)]],
    "usage": [[(50, 36, 1400)], [(200, 116, 1400)], [(100, 60, 1400)]],
    "missing": [[(60, 51, None), (40, 31, 1200)], [(100, 65, 1800)], [(100, 54, 1400)]],
    "dominance": [[(100, 87, 1000)], [(100, 67, 1000)], [(100, 58, 1000)]],
    "sparse": [[(8, 8, 1000)], [(15, 12, 2000)], [(16, 10, 3000)]],
}


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_sensitivity(archive_path, scenario):
    by_player = [[] for _ in range(10)]
    n = 0
    expected_v1 = []
    for hero, parts in enumerate(SCENARIOS[scenario]):
        players = set()
        for count, wins, trophies in parts:
            for i in range(count):
                n += 1
                player = 0 if scenario == "dominance" and hero == 0 and i < 80 else i % 10
                players.add(player)
                by_player[player].append(fixture(datetime(2027, 1, 1, tzinfo=timezone.utc) - timedelta(seconds=n),
                                                 f"#P{player}", EVENTS[0], hero, trophies, i < wins))
        total = sum(k for k, _, _ in parts)
        if total >= 30 and len(players) >= 5:
            expected_v1.append((meta_score.wilson_lower(sum(w for _, w, _ in parts)/total, total), hero))
    for player, entries in enumerate(by_player):
        save_battles(archive_path, f"#P{player}", entries)
    v1 = [(hero, round(score*100, 2)) for score, hero in sorted(expected_v1, reverse=True)]
    print(scenario, "V1", v1)
    assert [hero for hero, _ in v1] == ([] if scenario == "sparse" else [0, 1, 2])
    weight = meta_score.trophy_weight
    for label, fn in (("flat", lambda t: 1), ("half", lambda t: (1+weight(t))/2), ("proposed", weight)):
        with patch.object(meta_score, "trophy_weight", fn):
            snap = meta.build_snapshot(archive_path, datetime(2027, 1, 1, tzinfo=timezone.utc))
        rows = meta.report(snap, "7")["rows"]
        valid = [r for r in rows if r.eligible]
        for share in ([.6, .7, .8] if label == "proposed" else [.7]):
            scores = [(round(meta_score.meta_score(r.weighted.lower, r.usage, share), 2), r.name) for r in valid]
            print(label, share, sorted(scores, reverse=True))
        if label == "proposed":
            expected = {"tiers": [1, 2, 0], "usage": [1, 0, 2], "sparse": []}.get(scenario, [1, 2])
            assert [int(r.key)-16000000 for r in valid] == expected
