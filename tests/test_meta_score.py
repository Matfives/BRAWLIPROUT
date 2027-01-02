from contextlib import closing
import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app import community_meta as meta, map_center, meta_score
from app.battle_archive import save_battles
from app.trophy_history import save_trophy_points
from test_community_meta import NOW, FLAG, SHELLY, PAGE, battle, seed


def sample(when, tag="#P0", trophies=1000, **kwargs):
    item = battle(when, tag, **kwargs)
    pick = item["battle"]["teams"][0][0]["brawler"]
    if trophies is None:
        del pick["trophies"]
    else:
        pick["trophies"] = trophies
    return item


@pytest.mark.parametrize("value,weight", [
    (0, .5), (999, .5), (1000, 1), (1999, 1), (2000, 1.5), (2999, 1.5),
    (3000, 1.75), (3999, 1.75), (4000, 2), (17000, 5.25),
])
def test_weight_steps(value, weight):
    assert meta_score.trophy_weight(value) == weight


def test_actual_historical_counter_only(archive_path):
    items = [sample(NOW - timedelta(seconds=i), trophies=t)
             for i, t in enumerate([0, 2000, None, -1, True, 2.5, "6000", 2**64])]
    for item in items:
        item["battle"]["teams"][0][0]["brawler"]["prestigeLevel"] = 4
        item["battle"]["starPlayer"] = {"tag": "#P0", "brawler": {"id": SHELLY, "trophies": 9912}}
    save_battles(archive_path, "#P0", items)
    save_trophy_points(archive_path, "#P0", {"trophies": 30000, "brawlers": [
        {"id": SHELLY, "name": "SHELLY", "trophies": 6000, "prestigeLevel": 6}
    ]})
    snap = meta.build_snapshot(archive_path, NOW)
    row, = meta.report(snap, "7")["rows"]
    assert row.weighted.known == 2 and row.weighted.total == 2 and row.community.total == 8
    assert row.score is None and not row.recommended
    assert meta.report(snap, "7", tier="0")["games"] == 1
    assert meta.report(snap, "7", tier="2")["picks"] == 1
    assert meta.report(snap, "7", tier="4+")["games"] == 0


def test_weighted_denominators_draws_missing_and_unknown(archive_path):
    items = [sample(NOW - timedelta(seconds=i), trophies=t, result=r)
             for i, (t, r) in enumerate([(500, "victory"), (2000, "defeat"), (1000, "draw"),
                                         (1000, None), (None, "victory")])]
    items.append(sample(NOW - timedelta(seconds=6), key=SHELLY+1, trophies=4000))
    save_battles(archive_path, "#P0", items)
    snap = meta.build_snapshot(archive_path, NOW)
    data = meta.report(snap, "7", brawler=str(SHELLY))
    row, = data["rows"]
    assert (data["picks"], data["known"], data["weight"]) == (6, 5, 6)
    assert row.usage == pytest.approx(4/6)
    assert row.community.winrate == pytest.approx(200/3)
    assert row.weighted.winrate == 25
    assert row.weighted.effective == pytest.approx(4/2.5)
    assert sum(r.usage for r in meta.report(snap, "7")["rows"]) == pytest.approx(1)


def test_kish_clusters_mirrors_across_tiers(archive_path, monkeypatch):
    monkeypatch.setattr(meta, "PAGE_SIZE", 1)
    first, opponent = sample(NOW, trophies=500), sample(NOW, result="defeat")
    opponent["battle"]["teams"][1][0]["brawler"]["trophies"] = 2000
    opponent["battle"]["teams"].reverse()
    save_battles(archive_path, "#P0", [first, sample(NOW-timedelta(seconds=1))])
    save_battles(archive_path, "#OPP", [opponent])
    snap = meta.build_snapshot(archive_path, NOW)
    data = meta.report(snap, "7")
    row, = data["rows"]
    assert data["games"] == 2 and data["picks"] == 3
    assert row.weighted.winrate == 50
    assert row.weighted.effective == pytest.approx(9/5)
    assert [meta.report(snap, "7", tier=t)["games"] for t in ["0", "1", "2"]] == [1, 1, 1]
    assert meta.report(snap, "7", tier="2")["rows"][0].weighted.winrate == 0


def test_uniform_weights_recover_v1_wilson_and_score(archive_path):
    seed(archive_path)
    row, = meta.report(meta.build_snapshot(archive_path, NOW), "7")["rows"]
    assert row.weighted.effective == 30
    assert row.weighted.lower == pytest.approx(.74379, abs=.0001)
    assert row.weighted.lower == meta._wilson(row.community)
    assert row.score == pytest.approx(70*row.weighted.lower+30)
    assert row.reliability == "Modérée"


@pytest.mark.parametrize("personal,known,reason", [
    (50, 100, "Un profil"), (10, 69, "Couverture"), (10, 70, ""), (10, 100, ""),
])
def test_dominance_and_coverage(archive_path, personal, known, reason):
    for i in range(10):
        tag = f"#P{i}"
        indices = range(personal) if not i else range(personal+i-1, 100, 9)
        save_battles(archive_path, tag, [sample(NOW-timedelta(seconds=j), tag,
                                             trophies=1000 if j < known else None) for j in indices])
    data = meta.report(meta.build_snapshot(archive_path, NOW), "7", tag="#P0")
    row, = data["rows"]
    assert row.reason.startswith(reason)
    assert bool(data["top"]) == bool(data["advice"]) == (not reason)
    if not reason and known == 100:
        assert row.reliability == "Élevée"


def test_single_heavy_player_and_effective_size(archive_path):
    seed(archive_path)
    save_battles(archive_path, "#P5", [sample(NOW-timedelta(hours=1), "#P5", 80000)])
    row, = meta.report(meta.build_snapshot(archive_path, NOW), "7")["rows"]
    assert row.decisive_games == 31 and row.weighted.effective < 10
    assert not row.eligible and row.score is None


def test_missing_other_brawler_disables_score_until_tier_selected(archive_path):
    seed(archive_path)
    save_battles(archive_path, "#P0", [
        sample(NOW - timedelta(minutes=i+1), trophies=None, key=SHELLY+1) for i in range(20)
    ])
    snap = meta.build_snapshot(archive_path, NOW)
    row, = meta.report(snap, "7", brawler=str(SHELLY))["rows"]
    assert row.weighted.known == 30 and row.reason.startswith("Couverture")
    assert row.score is None
    one_tier = meta.report(snap, "7", tier="1")
    assert one_tier["picks"] == 30 and one_tier["top"][0].usage == 1


def test_score_boundaries_and_relative_weights():
    assert meta_score.wilson_lower(0, 40.2) == 0
    assert meta_score.meta_score(0, 0) == 0
    assert meta_score.meta_score(1, 1) == 100
    assert meta_score.meta_score(.5, .1) == pytest.approx(38)
    assert meta_score.meta_score(.5, .1, .6) == pytest.approx(34)


def test_legacy_showdown_players_trophies(archive_path):
    item = sample(NOW, trophies=4260, mode="soloShowdown")
    battle_data = item["battle"]
    battle_data["players"] = [t[0] for t in battle_data.pop("teams")]
    battle_data["rank"] = 1
    save_battles(archive_path, "#P0", [item])
    data = meta.report(meta.build_snapshot(archive_path, NOW), "7", tier="4+")
    assert data["rows"][0].weighted.wins == 2 and data["games"] == 1


def seed_other_maps(path, now):
    for i in range(10):
        tag = f"#P{i}"
        save_battles(path, tag, [
            sample(now - timedelta(seconds=100+i*100+j), tag, arena=15000008, key=SHELLY+j%4,
                   result="defeat" if j//4 < j%4 else "victory")
            for j in range(20)
        ])


def rotation(path, now):
    live = {"startTime": (now - timedelta(hours=1)).isoformat(),
            "endTime": (now + timedelta(hours=1)).isoformat(), "event": battle()["event"]}
    map_center.save_cache(map_center.cache_path(path), dict(rows=[live], updated=int(now.timestamp()), retry=0))


def test_mode_only_when_no_card_candidate_and_no_cross_mode(archive_path):
    seed_other_maps(archive_path, NOW)
    ranks = meta.Rankings(meta.build_snapshot(archive_path, NOW), "7")
    fallback = ranks.choices("gemGrab", "15000007")
    assert fallback["fallback"] and len(fallback["top"]) == 3 and fallback["local_games"] == 0
    assert not ranks.choices("heist", "15000007")["top"]
    seed(archive_path)
    ranks = meta.Rankings(meta.build_snapshot(archive_path, NOW), "7")
    local = ranks.choices("gemGrab", "15000007")
    assert not local["fallback"] and len(local["top"]) == 1
    assert local["top"][0].games == 30


def test_map_center_matches_detail_and_disabled_path(client_factory, archive_path, monkeypatch):
    client, calls = client_factory()
    now = datetime.now(timezone.utc)
    seed_other_maps(archive_path, now)
    rotation(archive_path, now)
    with patch.object(meta.cache, "read", side_effect=AssertionError):
        assert "meta-picks" not in client.get("/map-center").text
    monkeypatch.setenv(FLAG, "1")
    center = client.get("/map-center")
    detail = client.get(PAGE+"?mode=gemGrab&map=15000007")
    assert "Repli sur le mode" in detail.text and "Aucun résultat" in detail.text
    picks = center.context["cards"][0]["meta"]["top"]
    assert len(picks) == 3 and picks == detail.context["analysis"]["top"]
    assert all(r.name in center.text for r in picks)
    assert "/community-meta?mode=gemGrab&amp;map=15000007" in center.text
    assert "meta-picks" not in client.get(PAGE+"?tier=3").text
    assert client.get(PAGE+"?tier=unknown").status_code == 400
    with patch.object(meta.cache, "read", side_effect=sqlite3.OperationalError("sensitive")):
        failed = client.get("/map-center")
        assert failed.status_code == 200 and "indisponible" in failed.text and "sensitive" not in failed.text
    assert not calls
    with closing(sqlite3.connect(archive_path)) as db:
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name LIKE '%meta%'").fetchall()
    assert not archive_path.with_name("rotations.sqlite3").exists()
