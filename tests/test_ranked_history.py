from datetime import datetime, timedelta, timezone

from app.collection import CollectionResult
from app.ranked_history import read_ranked_history, save_ranked_profile

PLAYER = "#2ABC123"


def test_no_elo_from_trophies_or_records(archive_path, client_factory):
    save_ranked_profile(archive_path, PLAYER, {
        "trophies": 50000, "highestSeasonRankedElo": 9000, "rankedElo": True,
        "rankedRank": -1, "brawlers": [{"rank": 20}],
    }, datetime.now(timezone.utc))
    assert not archive_path.exists()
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
    assert "Rang 4" in updated.text and "ELO indisponible" in updated.text
    assert "chart-gap" in updated.text
