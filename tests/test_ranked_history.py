import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.collection import CollectionResult
from app.import_ranked import import_ranked
from app.ranked_history import read_ranked_history, save_ranked_profile
from app.sqlite_backup import verify_quarantine_schema

PLAYER = "#2ABC123"


def test_no_elo_from_trophies_or_records(archive_path, client_factory):
    save_ranked_profile(archive_path, PLAYER, {
        "trophies": 50000, "highestSeasonRankedElo": 9000, "rankedElo": True,
        "rankedRank": -1, "brawlers": [{"rank": 20}],
    }, datetime.now(timezone.utc))
    assert not archive_path.exists() and not archive_path.with_name(archive_path.name + ".ranked.sqlite3").exists()
    client, calls = client_factory()
    page = client.get("/local/ranked")
    assert "Rang indisponible" in page.text and "ELO indisponible" in page.text
    assert "Évolution de l’ELO" not in page.text and not calls


def test_collected_profile_points_are_dated_scoped_and_filtered(archive_path, client_factory):
    client, calls = client_factory()
    now = datetime.now(timezone.utc)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    save_ranked_profile(archive_path, PLAYER, {"rankedElo": 0}, start - timedelta(days=10))
    save_ranked_profile(archive_path, "#OTHER", {"rankedElo": 999}, start)
    for minute, elo in enumerate((700, 700, 725)):
        profile = {"rankedRankName": "Bronze II", "rankedElo": elo, "rankedSeasonId": 2}
        client.app.state.collector._save(PLAYER, CollectionResult(
            profile=profile, fetched_at=start + timedelta(minutes=minute),
        ))
    history = read_ranked_history(archive_path, PLAYER, None)
    assert [point.trophies for point in history.points] == [0, 700, 725]
    page = client.get("/local/ranked?period=7")
    assert "Bronze II" in page.text and "725 ELO" in page.text
    assert "Évolution de l’ELO" in page.text and "Voir les relevés (2)" in page.text
    assert "700 ELO" in page.text and "700 trophées" not in page.text and not calls
    save_ranked_profile(archive_path, PLAYER, {"rankedRank": 4}, now)
    updated = client.get("/local/ranked")
    assert "Argent I" in updated.text and "ELO indisponible" in updated.text
    assert "chart-gap" in updated.text


def test_ranked_storage_uses_only_the_main_database(archive_path):
    save_ranked_profile(archive_path, PLAYER, {"rankedElo": 1200}, datetime.now(timezone.utc))
    assert not archive_path.with_name(archive_path.name + ".ranked.sqlite3").exists()
    with closing(sqlite3.connect(archive_path)) as db:
        verify_quarantine_schema(db)
        assert db.execute("SELECT player_tag, elo FROM ranked_profile_points").fetchall() == [(PLAYER, 1200)]


def test_import_old_ranked_file_is_explicit_atomic_and_repeatable(archive_path):
    legacy = archive_path.with_name(archive_path.name + ".ranked.sqlite3")
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    save_ranked_profile(legacy, PLAYER, {"rankedElo": 1200}, now)
    save_ranked_profile(legacy, PLAYER, {"rankedElo": 1200}, now + timedelta(minutes=5))
    save_ranked_profile(legacy, PLAYER, {"rankedElo": 1250}, now + timedelta(minutes=10))
    save_ranked_profile(archive_path, "#OTHER", {"rankedElo": 999}, now)
    original = legacy.read_bytes()
    assert not read_ranked_history(archive_path, PLAYER, None).points
    save_ranked_profile(archive_path, PLAYER, {"rankedElo": 1200}, now)
    assert import_ranked(archive_path) == 1
    assert import_ranked(archive_path) == 0
    assert read_ranked_history(archive_path, PLAYER, None) == read_ranked_history(legacy, PLAYER, None)
    assert read_ranked_history(archive_path, "#OTHER", None).elo == 999
    with closing(sqlite3.connect(archive_path)) as db:
        seen = db.execute("SELECT MIN(last_seen) FROM ranked_profile_points WHERE player_tag=?", (PLAYER,)).fetchone()
        assert datetime.fromisoformat(seen[0]) == now + timedelta(minutes=5)
    assert legacy.read_bytes() == original

    conflicting = archive_path.with_name("conflict.sqlite3")
    conflicting.with_name("conflict.sqlite3.ranked.sqlite3").write_bytes(original)
    save_ranked_profile(conflicting, PLAYER, {"rankedElo": 1300}, now + timedelta(minutes=10))
    with pytest.raises(ValueError, match="contradictoires"):
        import_ranked(conflicting)
    assert [point.trophies for point in read_ranked_history(conflicting, PLAYER, None).points] == [1300]

def test_confirmed_season_break_preserves_exact_observations(archive_path, client_factory):
    now = datetime.now(timezone.utc)
    for i, (season, elo) in enumerate([(7, 7200), (7, 7100), (8, 200), (8, 220)]):
        save_ranked_profile(archive_path, PLAYER, {"rankedSeasonId": season, "rankedElo": elo},
                            now - timedelta(hours=5-i))
    client, calls = client_factory()
    page = client.get("/local/ranked")
    assert len(page.context["chart"]["segments"]) == 2
    assert "200 ELO · Nouvelle saison" in page.text
    assert page.text.count("Nouvelle saison") == 1
    assert "Voir les relevés (4)" in page.text and not calls
