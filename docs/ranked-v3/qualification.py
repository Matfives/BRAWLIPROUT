"""Tests sur SQLite temporaire et HTML TestClient, sans connexion externe."""
from datetime import timedelta
from pathlib import Path
from statistics import median
from time import perf_counter

import pytest

from app.battle_archive import save_battles
from app.ranked_v3.archive import _load
from test_ranked_v3 import BASE, TAG, games, profile

OUT = Path(".pytest_cache/ranked-v3")
MAPS = [("gemGrab", "Hard Rock Mine", 15000007), ("brawlBall", "Backyard Bowl", 15000024),
        ("heist", "Safe Zone", 15000019), ("knockout", "Goldarm Gulch", 15000367)]
SEQS = ["VV", "DVV", "VDV", "VDD", "DD", "DVD"]


def fixture(i, t, seq):
    mode, arena, ident = MAPS[i % len(MAPS)]
    for item in games(seq, t, i % 6 * 6):
        item["event"] = dict(id=ident, mode=mode, map=arena)
        for player in item["battle"]["teams"][1]:
            if player["brawler"]["id"] == 16000033:
                player["brawler"]["id"] = 16000036
        yield item


def test_views(client_factory, archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_RANKED_V3_ENABLED", "1")
    client, calls = client_factory()
    OUT.mkdir(exist_ok=True, parents=True)

    def save(name, query=""):
        page = client.get("/local/ranked"+query)
        assert page.status_code == 200 and 'class="rv"' in page.text
        (OUT / (name+".html")).write_text(page.text, encoding="utf8")

    save("empty")
    save_battles(archive_path, TAG, list(games("VD")))
    save("sparse", "?tab=matchups&unit=round")
    for day, elo in enumerate([4650, 4780, 4750, 4910, 4840, 5090, 5210, 5180, 5360, 5270, 5460, 5590]):
        at = BASE+timedelta(days=day, hours=1)
        profile(archive_path, at, elo, 17)
        batch = []
        for n in range(12):
            i = day*12+n
            start = at+timedelta(minutes=n*12+1)
            seq = SEQS[(i%6 + day//4) % 6] if day<9 else SEQS[i%3]
            batch.extend(fixture(i, start, seq))
            profile(archive_path, start+timedelta(minutes=6), elo+15, 17)
        save_battles(archive_path, TAG, batch)
    for tab in ("overview", "performance", "matchups", "teams", "history"):
        save(tab, "?tab="+tab)
    save("filtered", "?tab=matchups&mode=gemGrab&map=Hard+Rock+Mine&brawler=16000000&opponent=16000003")
    assert not calls


@pytest.mark.parametrize("volume", [10000, 50000, 100000])
def test_bench(volume, client_factory, archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_RANKED_V3_ENABLED", "1")
    client, calls = client_factory()
    batch = []
    for i in range(volume//5*2):
        seq = ("VV", "DVD", "DD", "DVV")[i % 4]
        batch.extend(fixture(i, BASE-timedelta(minutes=8*i), seq))
        if len(batch) == 2500:
            save_battles(archive_path, TAG, batch)
            batch = []
    _load.cache_clear()
    def measure(tab):
        start = perf_counter()
        response = client.get("/local/ranked?tab="+tab)
        elapsed = perf_counter()-start
        assert response.status_code == 200
        assert response.context["stats"]["rounds"].total == volume
        assert response.context["stats"]["covered"] == volume
        return round(elapsed*1000)
    cold = measure("overview")
    warm = [median(measure(tab) for _ in range(3)) for tab in ("overview", "matchups", "teams", "history")]
    print(volume, cold, warm, _load.cache_info())
    assert not calls


def test_sensitivity(archive_path):
    """Jeu de stress volontairement biaisé. Dix pertes de manche indétectables."""
    from app.ranked_v3.archive import snapshot

    batch = []
    actual = {}
    for i in range(100):
        start = BASE+timedelta(minutes=10*i)
        sequence = SEQS[i % 6] if i < 60 else "VDV"
        entries = list(fixture(i, start, sequence))
        actual[start] = f"{sequence.count('V')}–{sequence.count('D')}"
        if 60 <= i < 80:
            entries.pop()
        if 80 <= i < 90:
            entries.pop(1)
        if i >= 90:
            # La manche perdue est absente, l’écart résiduel reste compatible.
            entries.pop(1)
            entries[-1]["battleTime"] = (start+timedelta(seconds=115)).isoformat()
        batch.extend(entries)
    save_battles(archive_path, TAG, batch[::-1])
    groups = snapshot(archive_path, TAG)[0]
    found = {g.rounds[0].at: g.score for g in groups if g.kind}
    correct = sum(actual[at] == score for at, score in found.items())
    print(len(actual), len(found), correct, len(batch), sum(len(g.rounds) for g in groups if g.kind))
    assert len(groups) == 100 and len(found) == 70 and correct == 60
