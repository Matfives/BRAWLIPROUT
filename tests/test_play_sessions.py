from datetime import datetime, timedelta, timezone

import pytest
from test_account_pages import _enter, _reply, _set_primary

from app.battle_archive import save_battles
from app.play_sessions import Match, report, segment, KEY
from app.ranked_history import save_ranked_profile

START = datetime(2026, 6, 5, 21, 45, tzinfo=timezone.utc)
TAG = "#MATHIS"


def battle(minutes, result="victory", rank=False, delta=8):
    return {"battleTime": (START + timedelta(minutes=minutes)).isoformat(),
            "event": {"mode": "brawlBall", "map": "Stade", "id": 15000001},
            "battle": {"type": "soloRanked" if rank else "ranked", "result": result,
                       "trophyChange": delta, "teams": [[
                           {"tag": TAG, "brawler": {"name": "COLT"}},
                           {"tag": "#8JADE", "name": "Jade"}]]}}


@pytest.mark.parametrize("gap,sizes", [(20, [2, 1, 1, 1, 1]), (30, [3, 1, 1, 1]), (45, [5, 1])])
def test_segmentation(gap, sizes):
    matches = [Match(START + timedelta(minutes=i), "rank", "draw", None)
               for i in [0, 5, 28, 58, 97, 142]]
    assert [len(g) for g in segment(matches, timedelta(minutes=gap))] == sizes


def test_cross_midnight_unknown_partial_and_private(archive_path, monkeypatch):
    save_battles(archive_path, TAG, [battle(0), battle(7, "draw", True), battle(12, None, delta=None),
                                    battle(19, "defeat"), battle(49, "draw", True), {}])
    options = dict(days=1, now=START + timedelta(days=1, minutes=10))
    data = report(archive_path, TAG, **options)
    assert data["missing"] == 1
    second, first = data["sessions"]
    assert second["kind"] == "rank" and second["results"].winrate is None
    assert first["kind"] == "mixed" and first["minutes"] == 19
    assert first["results"].winrate == 50 and first["results"].unknown == first["results"].draws == 1
    assert first["trophies"] is None and (first["known"], first["expected"]) == (2, 3)
    keys = [first["key"], second["key"]]
    detail = report(archive_path, TAG, keys=keys, **options)["details"][0]
    assert detail["trophy_line"] == []
    assert detail["line"] == [1, 1, 1, 0]
    assert detail["tables"]["Coéquipiers"][0][1].total == 4
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#8JADE")
    assert "Jade" not in repr(report(archive_path, TAG, keys=keys, **options))
    with pytest.raises(LookupError):
        report(archive_path, "#8VEGA", keys=keys, **options)
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", TAG)
    with pytest.raises(LookupError):
        report(archive_path, TAG, **options)


@pytest.mark.parametrize("before,season,expected", [(-5, 3, 21), (-16, 3, None), (-5, 4, None), (-5, None, None)])
def test_rank_observations(archive_path, before, season, expected):
    save_battles(archive_path, TAG, [battle(0, rank=True), battle(3, rank=True)])
    for minutes, elo, number in [(before, 1000, 3), (6, 1021, season)]:
        save_ranked_profile(archive_path, TAG, {"rankedElo": elo, "rankedSeasonId": number},
                            START + timedelta(minutes=minutes))
    row = report(archive_path, TAG, keys=[START.strftime(KEY)], now=START+timedelta(days=1))["details"][0]
    assert (row["elo"] and row["elo"]["delta"]) == expected
    assert row["trophies"] is None


def test_compacted_elo_and_distant_comparison(archive_path):
    save_battles(archive_path, TAG, [battle(0, rank=True), battle(90, rank=True)])
    for minute, value in [(-90, 1000), (-15, 1000), (15, 1010), (80, 1100), (91, 1095)]:
        save_ranked_profile(archive_path, TAG, {"rankedElo": value, "rankedSeasonId": 2},
                            START + timedelta(minutes=minute))
    keys = [(START + timedelta(minutes=i)).strftime(KEY) for i in (0, 90)]
    now = START + timedelta(hours=2)
    rows = report(archive_path, TAG, keys=keys, now=now)["details"]
    assert [s["elo"]["delta"] for s in rows] == [10, -5]
    assert report(archive_path, TAG, keys=keys[:1], now=now)["details"][0]["elo"] == rows[0]["elo"]


def test_limits_filters_trends_and_streaks(archive_path):
    save_battles(archive_path, TAG, [battle(i*60+j, "victory" if i < 5 or j < 3 else "defeat")
                                    for i in range(11) for j in range(6)])
    opts = dict(now=START + timedelta(days=2))
    data = report(archive_path, TAG, page=2, **opts)
    assert len(data["sessions"]) == 1 and data["pages"] == 2
    assert data["trends"]["spread"] == 50
    assert [r.decisive for r in data["trends"]["periods"]] == [30, 30]
    assert not report(archive_path, TAG, kind="rank", **opts)["sessions"]
    s = report(archive_path, TAG, keys=[START.strftime(KEY)], **opts)["details"][0]
    assert s["trophy_line"] == [8, 16, 24, 32, 40, 48]
    assert s["streak"]["victory"] == 6 and s["trophies"] == 48
    assert s["leaders"]["Modes"][1].decisive == 6 and len(s["halves"]) == 2
    with pytest.raises(LookupError):
        report(archive_path, TAG, keys=[(START + timedelta(minutes=1)).strftime(KEY)], **opts)


def test_isolated_and_inconclusive_results(archive_path):
    save_battles(archive_path, TAG, [battle(0, None, delta=0), battle(30, "draw", delta=0)])
    opts = dict(now=START + timedelta(minutes=30))
    s = report(archive_path, TAG, **opts)
    assert len(s["sessions"]) == 2 and s["trends"]["total"].winrate is None
    assert s["trends"]["spread"] is None and not s["trends"]["periods"]
    first = report(archive_path, TAG, keys=[START.strftime(KEY)], **opts)["details"][0]
    assert first["trophy_line"] == [0] and not first["halves"] and not first["leaders"]
    assert all(r.winrate is None for _, r in first["intervals"])


def test_private_pages_and_export(client_factory, archive_path, monkeypatch):
    client, calls = client_factory(_reply)
    url = "/sessions-jeu"
    key = START.strftime(KEY)
    detail = url + "/" + key
    for target in [url, detail, detail + "/resume"]:
        assert client.get(target, follow_redirects=False).status_code == 303
    _enter(client, "Orion")
    assert client.get(url, follow_redirects=False).status_code == 303
    _set_primary(client, "/joueurs/MATHIS")
    save_battles(archive_path, TAG, [battle(0), battle(5), battle(55, "defeat")])
    before = len(calls)
    listing = client.get(url + "?days=0")
    assert listing.status_code == 200 and detail in listing.text
    assert "no-store" in listing.headers["cache-control"]
    assert "Jade" in client.get(detail).text
    other = (START + timedelta(minutes=55)).strftime(KEY)
    assert "Face à face" in client.get(detail+"?compare="+other).text
    assert client.get(detail+"?compare="+key).status_code == 404
    assert client.get(url+"/invalide").status_code == 404
    summary = client.get(detail+"/resume")
    assert summary.json()["wins"] == 2 and "no-store" in summary.headers["cache-control"]
    assert not any(value in summary.text for value in ("Jade", TAG, "#8JADE", "Orion"))
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#8JADE")
    assert "Jade" not in client.get(detail).text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", TAG)
    assert client.get(detail+"/resume", follow_redirects=False).status_code == 303
    assert len(calls) == before


def test_load_limits_recover_and_no_partial_response(client_factory, archive_path, monkeypatch):
    from app import play_session_pages as pages

    client, _ = client_factory(_reply)
    _enter(client, "Orion")
    _set_primary(client, "/joueurs/MATHIS")
    url = "/sessions-jeu?days=0"
    with pages._FULL:
        busy = client.get(url)
        assert busy.status_code == 503 and busy.headers["retry-after"] == "5"
        assert client.get("/sessions-jeu").status_code == 200
    with pages._READS, pages._READS:
        assert client.get("/sessions-jeu").status_code == 503
    save_battles(archive_path, TAG, [battle(i) for i in range(500)])
    with monkeypatch.context() as patch:
        patch.setattr(pages, "READ_SECONDS", 0)
        interrupted = client.get(url)
        assert interrupted.status_code == 503 and "no-store" in interrupted.headers["cache-control"]
    assert client.get(url).status_code == 200
    key = START.strftime(KEY)
    page = client.get("/sessions-jeu/" + key)
    assert 'data-profile="#MATHIS"' in page.text
    export = "/sessions-jeu/" + key + "/resume"
    assert client.get(export, headers={"X-BST-Profile": "#8JADE"}).status_code == 409
    assert client.get(export, headers={"X-BST-Profile": TAG}).status_code == 200
