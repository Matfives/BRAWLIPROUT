from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.battle_archive import save_battles
from app.ranked_history import save_ranked_profile
from app.ranked_stats import RankedFilters
from app.ranked_v3.report import ranked_dashboard

TAG = "#2ABC123"
BASE = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)


def games(seq, start=BASE, offset=0):
    for i, result in enumerate(seq):
        members = [dict(tag=tag, brawler=dict(id=16000000+index+offset))
                   for index, tag in enumerate((TAG, "#A1", "#A2", "#B1", "#B2", "#B3"))]
        yield dict(battleTime=(start+timedelta(seconds=i*100)).isoformat(),
                   event=dict(id=15000007, map="Hard Rock Mine", mode="gemGrab"),
                   battle=dict(type="soloRanked", teams=[members[:3], members[3:]], duration=86,
                               result=dict(V="victory", D="defeat", N="draw", X="missing")[result]))


def report(path, tab="overview", **params):
    return ranked_dashboard(path, TAG, RankedFilters(), dict(tab=tab, **params), None, 1)


def profile(path, at, elo, season):
    save_ranked_profile(path, TAG, dict(rankedRankName="Gold I" if elo<3000 else "Mythic I",
                                        rankedElo=elo, rankedSeasonId=season), at)


@pytest.mark.parametrize("seq,score", [("VV", "2–0"), ("VDV", "2–1"), ("DVV", "2–1"),
                                       ("DD", "0–2"), ("VDD", "1–2"), ("DVD", "1–2"),
                                       ("VNDNV", "2–1")])
def test_scores_and_idempotence(archive_path, seq, score):
    items = list(games(seq))
    items[1]["battle"]["teams"][0].reverse()
    items[1]["battle"]["teams"].reverse()
    for _ in range(2):
        save_battles(archive_path, TAG, items[::-1]+items)
        stats = report(archive_path)["stats"]
        assert stats["scores"] == {score: 1}
        assert stats["rounds"].total == len(seq) == stats["covered"]
        assert stats["rounds"].draws == seq.count("N")
        assert stats["series"].victories == int(seq[-1]=="V")
        assert stats["comeback"].total == int(seq[0]=="D")
        assert stats["conversion"].total == int(seq[0]=="V")
        assert stats["final"].total == int("1" in score)


@pytest.mark.parametrize("change", ["ally", "foe", "pick", "map", "mode", "type", "missing",
                                     "gap", "duration", "duplicate_tag", "interrupted", "switch"])
def test_split(archive_path, change):
    items = list(games("VV"))
    second = items[1]
    b = second["battle"]
    a, f = b["teams"]
    if change == "ally":
        a[1]["tag"] = "#AA"
    if change == "foe":
        f[2]["tag"] = "#CC"
    if change == "pick":
        a[1]["brawler"], a[2]["brawler"] = a[2]["brawler"], a[1]["brawler"]
    if change == "map":
        second["event"]["id"] += 1
    if change == "mode":
        second["event"]["mode"] = "heist"
    if change == "type":
        b["type"] = "teamRanked"
    if change == "missing":
        f.pop()
    if change == "gap":
        second["battleTime"] = (BASE+timedelta(seconds=200)).isoformat()
    if change == "duration":
        for item in items:
            del item["battle"]["duration"]
    if change == "duplicate_tag":
        f[2]["tag"] = a[1]["tag"]
    if change == "interrupted":
        other = next(games("D", BASE+timedelta(seconds=50)))
        other["battle"]["type"] = "ranked"
        items.append(other)
    if change == "switch":
        a[1], f[1] = f[1], a[1]
    save_battles(archive_path, TAG, items)
    stats = report(archive_path)["stats"]
    assert stats["covered"] == 0 and stats["rounds"].total == 2


@pytest.mark.parametrize("seq", ["V", "VD", "VVV", "VXV", "ND"])
def test_partial(archive_path, seq):
    save_battles(archive_path, TAG, list(games(seq)))
    assert report(archive_path)["stats"]["unresolved"] == 1


def test_bo1_season_and_window(archive_path):
    profile(archive_path, BASE-timedelta(minutes=2), 1800, 3)
    save_battles(archive_path, TAG, list(games("V")))
    profile(archive_path, BASE+timedelta(minutes=1), 1900, 3)
    assert report(archive_path, "history", season="3", elo="1000")["journal"][0].kind == "BO1"
    assert not report(archive_path, season="4")["stats"]["rounds"].total
    profile(archive_path, BASE+timedelta(seconds=70), 4600, 4)
    save_battles(archive_path, TAG, list(games("VV")))
    assert not report(archive_path)["stats"]["bo3"]
    assert report(archive_path)["history"].delta is None
    assert report(archive_path)["best_rank"] == "Mythique I"
    start = BASE + timedelta(days=5)
    save_battles(archive_path, TAG, list(games("VV", start)))
    res = ranked_dashboard(archive_path, TAG, RankedFilters(period="7"), {}, None, 1,
                           now=start+timedelta(days=7, seconds=100))
    assert res["stats"]["rounds"].total == 1 and not res["stats"]["series"].total


def test_aggregation(archive_path):
    save_battles(archive_path, TAG, list(games("VVDDDVVVDVVVDD")))
    stats = report(archive_path)["stats"]
    assert stats["bo3"] == 6 and stats["series"].victories == 4
    assert stats["series"].winrate == pytest.approx(400/6)
    assert stats["rounds"].winrate == pytest.approx(800/14)
    assert stats["streaks"] == dict(victory=3, defeat=1)
    assert stats["comeback"].winrate == 100/3
    assert stats["final"].winrate == 100
    match = report(archive_path, "matchups", opponent="16000003")
    assert len(match["opponents"]["best"]) == len(match["pairs"]) == 1
    assert match["pairs"][0].stats.total == 6
    assert not report(archive_path, opponent="16000002")["stats"]["covered"]
    assert report(archive_path, "matchups", unit="round")["pairs"][0].stats.total == 14
    teams = report(archive_path, "teams")
    assert len(teams["duos"]["best"]) == 3
    assert teams["allies"]["best"][0].stats.total == teams["enemies"]["best"][0].stats.total == 6
    save_battles(archive_path, TAG, list(games("VVVV", BASE+timedelta(days=1), 10)))
    teams = report(archive_path, "teams")
    assert len(teams["allies"]["best"]) == 1
    assert teams["allies"]["detail"][-1].confidence == "Insuffisant"


def test_flag_permissions_and_render(client_factory, monkeypatch, archive_path):
    client, calls = client_factory()
    save_battles(archive_path, TAG, list(games("VVDVVD")))
    old = client.get("/local/ranked")
    assert "ranked-v3" not in old.text and old.text.count('class="battle-row"') == 6
    monkeypatch.setenv("BRAWL_RANKED_V3_ENABLED", "1")
    assert client.get("/ranked", follow_redirects=False).status_code == 303
    for tab in ("overview", "teams", "matchups", "performance", "history"):
        page = client.get("/local/ranked?tab="+tab)
        assert page.status_code == 200 and "ranked-v3" in page.text
        assert page.headers["cache-control"] == "no-store"
    assert "brawler-portraits" in page.text
    assert 'class="battle-row"' in client.get("/local/ranked?view=classic").text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#B1")
    assert "16000003.webp" not in client.get("/local/ranked?tab=history").text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", TAG)
    assert client.get("/joueurs/2ABC123/ranked").status_code == 404
    assert client.get("/local/ranked").status_code == 404
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "")
    monkeypatch.setenv("BRAWL_RANKED_V3_ENABLED", "0")
    assert old.text == client.get("/local/ranked").text
    assert not calls
    assert 'BRAWL_RANKED_V3_ENABLED: "${BRAWL_RANKED_V3_ENABLED:-0}"' in Path("compose.yaml").read_text()


def test_no_writes(archive_path, client_factory, monkeypatch):
    client, calls = client_factory()
    monkeypatch.setenv("BRAWL_RANKED_V3_ENABLED", "1")
    assert "Aucune manche" in client.get("/local/ranked").text
    save_battles(archive_path, TAG, list(games("VV")))
    before = archive_path.read_bytes()
    assert "2–0" in client.get("/joueurs/2ABC123/ranked?tab=history").text
    assert before == archive_path.read_bytes()
    archive_path.write_bytes(b"bad")
    assert "Archive locale indisponible" in client.get("/local/ranked").text
    assert not calls


@pytest.mark.parametrize("season,elo", [(2, 4700), (1, 4850)])
def test_profile_change_stops_group(archive_path, season, elo):
    profile(archive_path, BASE-timedelta(minutes=1), 4700, 1)
    profile(archive_path, BASE+timedelta(seconds=30), elo, season)
    profile(archive_path, BASE+timedelta(minutes=3), elo, season)
    save_battles(archive_path, TAG, list(games("VV")))
    assert report(archive_path)["stats"]["unresolved"] == 2


def test_time_convention_cannot_change_mid_series(archive_path):
    items = list(games("VDV"))
    items[1]["battle"]["duration"] = 20
    save_battles(archive_path, TAG, items)
    assert not report(archive_path)["stats"]["bo3"]


def test_history_filters_and_paging(archive_path, client_factory, monkeypatch):
    client, calls = client_factory()
    monkeypatch.setenv("BRAWL_RANKED_V3_ENABLED", "1")
    save_battles(archive_path, TAG, list(games("VV"*21)))
    filters = dict(tab="history", mode="gemGrab", map="Hard Rock Mine", brawler="16000000", opponent="16000003")
    page = client.get("/local/ranked", params=dict(filters, page=2))
    assert page.context["pages"] == 2 and len(page.context["journal"]) == 1
    assert page.context["stats"]["series"].victories == 21
    for key in ("mode", "map", "brawler", "opponent"):
        other = client.get("/local/ranked", params={**filters, key: "unknown"})
        assert "Aucune manche pour ces filtres" in other.text
    assert not calls


def test_legacy_and_missing_dates(archive_path):
    items = list(games("VV", BASE.replace(year=2023)))
    undated = next(games("D"))
    del undated["battleTime"]
    save_battles(archive_path, TAG, [*items, undated, undated])
    stats = report(archive_path)["stats"]
    assert stats["rounds"].total == 3 and not stats["series"].total


def test_aggregate_read_only_diagnostic(archive_path, monkeypatch):
    from scripts.ranked_v3_coverage import coverage

    save_battles(archive_path, TAG, list(games("VDV")))
    save_battles(archive_path, "#OTHER", list(games("D")))
    before = archive_path.read_bytes()
    assert coverage(archive_path) == dict(rounds=4, covered=3, bo1=0, bo3=1, unresolved=1, coverage_percent=75)
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#OTHER")
    assert coverage(archive_path)["coverage_percent"] == 100
    assert archive_path.read_bytes() == before


def test_cache_change_with_open_wal(archive_path):
    import sqlite3
    from contextlib import closing
    from app.ranked_v3.archive import _load

    with closing(sqlite3.connect(archive_path)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        save_battles(archive_path, TAG, list(games("V")))
        assert report(archive_path)["stats"]["unresolved"] == 1
        # SQLite peut créer ses fichiers auxiliaires à la première ouverture.
        report(archive_path)
        hits = _load.cache_info().hits
        report(archive_path)
        assert _load.cache_info().hits == hits+1
        save_battles(archive_path, TAG, list(games("VV")))
        assert report(archive_path)["stats"]["bo3"] == 1
        misses = _load.cache_info().misses
        save_battles(archive_path, "#OTHER", list(games("D")))
        assert report(archive_path)["stats"]["bo3"] == 1
        assert _load.cache_info().misses == misses+1
