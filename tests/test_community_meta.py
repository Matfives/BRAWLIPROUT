import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app import accounts, community_meta as meta, map_center
from app.account_pages import SESSION_COOKIE
from app.battle_archive import save_battles

NOW = datetime(2026, 12, 31, 16, tzinfo=timezone.utc)
FLAG = "BRAWL_COMMUNITY_META_ENABLED"
PAGE = "/community-meta"
SHELLY = 16000000


def battle(when=NOW, tag="#P0", key=SHELLY, result="victory", mode="gemGrab", arena=15000007):
    me = {"tag": tag, "name": "PrivateName", "brawler": {"id": key, "trophies": 1200}}
    other = {"tag": "#OPP", "brawler": {"id": SHELLY}}
    return {"battleTime": when.isoformat(),
            "event": {"mode": mode, "map": "Hard Rock Mine", "id": arena},
            "battle": {"mode": mode, "type": "ranked", "result": result,
                       "teams": [[me], [other]], "starPlayer": me, "trophyChange": 5}}


def seed(path, now=NOW, games=30, personal=10, players=5, wins=7):
    for i in range(players):
        tag = f"#P{i}"
        indices = range(personal) if not i else range(personal+i-1, games, players-1)
        save_battles(path, tag, [
            battle(now - timedelta(seconds=j), tag, result="defeat" if wins <= j < personal else "victory")
            for j in indices
        ])


def test_same_match_mirrors_opponents_and_simultaneous_games(archive_path, monkeypatch):
    monkeypatch.setattr(meta, "PAGE_SIZE", 1)
    first, second = battle(), battle(result="defeat")
    second["battle"]["teams"].reverse()
    save_battles(archive_path, "#P0", [first, first])
    save_battles(archive_path, "#OPP", [second])
    independent = battle(tag="#P1", key=SHELLY+1)
    independent["battle"]["teams"][1][0]["tag"] = "#P2"
    save_battles(archive_path, "#P1", [independent])
    snapshot = meta.build_snapshot(archive_path, NOW)
    data = meta.report(snapshot, "7", brawler=str(SHELLY), tag="#OPP")
    assert (data["games"], data["picks"]) == (2, 3)
    row, = data["rows"]
    assert row.games == row.decisive_games == 1
    assert row.community.total == 2 and row.community.winrate == 50
    assert row.personal.winrate == 0 and row.gap == -50
    assert not row.eligible and not data["advice"]


def test_filters_period_edges_and_denominators(archive_path):
    items = [battle(NOW - timedelta(days=d), result=r) for d, r in (
        (-1, "victory"), (0, "victory"), (1, "draw"), (7, None), (30, "defeat"), (31, "victory"))]
    items.append(battle(NOW - timedelta(hours=5), key=SHELLY+1, arena=15000008, mode="heist"))
    save_battles(archive_path, "#P0", items)
    snapshot = meta.build_snapshot(archive_path, NOW)
    assert [meta.report(snapshot, p)["games"] for p in meta.PERIODS] == [3, 4, 5]
    assert not meta.report(snapshot, "7", mode="heist", arena="15000007")["rows"]
    row, = meta.report(snapshot, "30", mode="gemGrab", arena="15000007")["rows"]
    assert row.community == meta.BattleResults(1, 1, 1, 1)
    assert row.community.winrate == 50 and row.gap is None
    data = meta.report(snapshot, "7", brawler=str(SHELLY))
    assert data["picks"] == 4 and data["rows"][0].community.total == 3


@pytest.mark.parametrize("games,personal,players,wins,eligible,advice", [
    (29, 10, 5, 10, False, False), (30, 10, 4, 10, False, False),
    (30, 9, 5, 9, True, False), (30, 10, 5, 5, True, False),
    (30, 10, 5, 6, True, True),
])
def test_thresholds(archive_path, games, personal, players, wins, eligible, advice):
    seed(archive_path, NOW, games, personal, players, wins)
    save_battles(archive_path, "#P0", [battle(NOW - timedelta(minutes=5), key=SHELLY+1)])
    data = meta.report(meta.build_snapshot(archive_path, NOW), "7", tag="#P0")
    row, small = data["rows"]
    assert row.eligible is eligible and bool(data["advice"]) is advice
    assert row.personal.decisive == personal and row.games == games
    assert small.community.winrate == 100 and not small.recommended


def test_safe_ranking():
    assert meta._wilson(meta.BattleResults(60, 40, 0, 0)) == pytest.approx(.502, abs=.001)
    assert meta._wilson(meta.BattleResults(60, 40, 0, 0)) > meta._wilson(meta.BattleResults(19, 11, 0, 0))


def test_shared_games_do_not_inflate_threshold(archive_path):
    for i in range(5):
        entries = []
        for j in range(12):
            entry = battle(NOW - timedelta(seconds=j))
            entry["battle"]["teams"][0] = [
                {"tag": f"#P{k}", "brawler": {"id": SHELLY}} for k in range(5)
            ]
            entries.append(entry)
        save_battles(archive_path, f"#P{i}", entries)
    data = meta.report(meta.build_snapshot(archive_path, NOW), "7", tag="#P0")
    row, = data["rows"]
    assert row.community.decisive == 60 and row.decisive_games == 12
    assert not row.eligible and not data["advice"]


def test_showdown_legacy_name_no_map_id_and_no_decisions(archive_path):
    item = battle(mode="soloShowdown", arena=None)
    raw = item["battle"]
    raw["players"] = [t[0] for t in raw.pop("teams")]
    raw["players"][0]["brawler"] = {"name": "shelly"}
    raw["rank"] = 5
    save_battles(archive_path, "#P0", [item])
    data = meta.report(meta.build_snapshot(archive_path, NOW), "7", arena="name:hard rock mine")
    row, = data["rows"]
    assert row.key == str(SHELLY) and row.community.draws == 1
    assert row.community.winrate is None and not data["advice"]


def test_bad_ambiguous_and_non_trophy_entries(archive_path):
    items = [battle(NOW - timedelta(seconds=i)) for i in range(7)]
    items[0]["battle"]["type"] = "soloRanked"
    items[1]["battle"]["teams"][0].append({"tag": "P0"})
    items[2]["battle"]["teams"][0][0]["tag"] = "ABSENT"
    items[3]["event"].pop("map")
    items[4]["battle"]["teams"][0][0].pop("brawler")
    items[5]["battle"]["teams"][0][0]["brawlers"] = [{"id": SHELLY}]
    items[6]["event"]["mode"] = "duels"
    save_battles(archive_path, "#P0", items)
    save_battles(archive_path, "#P1", [battle(tag="#P1")])
    save_battles(archive_path, "#P2", [battle(tag="#P2")])  # Adversaire commun à la même seconde.
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("INSERT INTO battles VALUES ('#BAD', 'bad', ?, '{', NULL)", (NOW.isoformat(timespec="microseconds"),))
    assert not meta.build_snapshot(archive_path, NOW).buckets


def test_cache_paging_expiration_withdrawal_and_index(archive_path, monkeypatch):
    seed(archive_path)
    with closing(sqlite3.connect(archive_path)) as db:
        plan = db.execute("EXPLAIN QUERY PLAN " + meta.READ_PAGE, ("", "z", "", 0, 1000, 512)).fetchall()
        assert "battles_played_at" in str(plan) and "TEMP B-TREE" not in str(plan)
    cache = meta.MetaCache()
    with patch.object(meta, "build_snapshot", wraps=meta.build_snapshot) as build:
        with ThreadPoolExecutor(4) as pool:
            snapshots = list(pool.map(lambda _: cache.read(archive_path, NOW), range(8)))
        assert build.call_count == 1
        assert cache.read(archive_path, NOW + meta.TTL) is not snapshots[0]
        monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "opp")
        assert not cache.read(archive_path, NOW + meta.TTL).buckets
        assert build.call_count == 3


def test_disabled_and_empty(client_factory, archive_path, monkeypatch):
    client, requests = client_factory()
    assert client.get(PAGE).status_code == 404
    assert PAGE not in client.get("/map-center").text
    monkeypatch.setenv(FLAG, "1")
    assert PAGE in client.get("/map-center").text
    assert "Aucune partie exploitable" in client.get(PAGE).text
    assert client.get(PAGE + "?period=999").status_code == 400
    assert not requests and not archive_path.exists()
    with patch.object(meta.cache, "read", side_effect=sqlite3.OperationalError("sensitive")):
        body = client.get(PAGE).text
        assert "Archive indisponible" in body and "sensitive" not in body


def test_read_only_restored_archive_without_timestamp_index(archive_path):
    save_battles(archive_path, "#P0", [battle()])
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("DROP INDEX battles_played_at")
        db.execute("DROP INDEX battles_archived_at")
        db.execute("ALTER TABLE battles DROP COLUMN archived_at")
    before = archive_path.read_bytes()
    assert meta.report(meta.build_snapshot(archive_path, NOW), "7")["games"] == 1
    assert archive_path.read_bytes() == before


def test_private_advice_live_links_and_public_view(client_factory, archive_path, monkeypatch):
    monkeypatch.setenv(FLAG, "true")
    client, requests = client_factory()
    token = accounts.create_account(archive_path, "CamilleTest", "phrase-de-test-seulement")
    client.cookies.set(SESSION_COOKIE, token)
    assert accounts.save_primary_profile(archive_path, token, "#P0", "Mathis")
    now = datetime.now(timezone.utc)
    seed(archive_path, now)
    live = {"startTime": (now - timedelta(hours=1)).isoformat(),
            "endTime": (now + timedelta(hours=1)).isoformat(), "event": battle()["event"]}
    future = dict(live, startTime=(now + timedelta(minutes=5)).isoformat(),
                  event=dict(live["event"], map="Next", id=15000011))
    path = map_center.cache_path(archive_path)
    state = dict(rows=[live, future], updated=int(now.timestamp()), retry=0)
    map_center.save_cache(path, state)
    before = path.read_bytes()
    response = client.get(PAGE + "?mode=gemGrab&map=15000007&tag=P2")
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    assert "7 V / 10 déc." in response.text and "27 V / 30 déc." in response.text
    assert "-20,0 pts" in response.text and "cm-choices" in response.text
    assert "Pourquoi Shelly" in response.text and "70 %" in response.text
    assert "Plan et horaires" in response.text and "Next" not in response.text
    stats = client.get(response.context["personal_url"])
    assert stats.status_code == 200 and stats.context["report"].selected_map == "Hard Rock Mine"
    assert stats.context["filters"].period == "7"
    assert "/community-meta?mode=gemGrab&amp;map=15000007" in client.get("/map-center/cartes/gemGrab-15000007").text
    client.cookies.clear()
    public = client.get(PAGE + "?tag=P0").text
    assert "méta mondiale" in public and "30 parties uniques" in public
    assert "90 %" in public and "30 déc." in public and "Ton taux" not in public
    filtered = client.get(PAGE + "?brawler=16000001").text
    assert "Échantillon insuffisant" in filtered and "90 %" not in filtered
    for secret in ("cm-choices", "7 V / 10 déc.", "#P0", "PrivateName", "CamilleTest", token):
        assert secret not in public
    assert path.read_bytes() == before
    map_center.save_cache(path, dict(state, updated=state["updated"] - map_center.TTL))
    with patch.object(meta.cache, "read", side_effect=AssertionError):
        assert "meta-picks" not in client.get("/map-center").text
    stale = client.get(PAGE).text
    assert "Aucune rotation" in stale and "30 parties uniques" in stale
    assert "Aucun résultat" in client.get(PAGE + "?mode=heist").text
    assert not requests
