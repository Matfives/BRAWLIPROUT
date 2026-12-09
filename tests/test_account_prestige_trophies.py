import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.account_prestige_trophies import (
    prestige_trophy_total,
    read_account_prestige_trophy_history,
    save_account_prestige_trophies,
)
from app.battle_archive import save_battles
from app.presentation import PARIS
from app.trophy_history import TrophyPoint, TrophyVariation, save_trophy_points

PLAYER = "#2ABC123"
NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
REFERENCE = ((0, 900), (1, 0), (1, 300), (2, 300))


def _brawlers(*observations):
    return [
        {"id": 16000000 + index, "trophies": trophies, "prestigeLevel": prestige}
        for index, (prestige, trophies) in enumerate(observations)
    ]


def _save(path, recorded_at, *observations, tag=PLAYER):
    save_account_prestige_trophies(path, tag, {"brawlers": _brawlers(*observations)}, recorded_at=recorded_at)


def test_uses_the_cumulative_count_once_and_records_a_real_zero(archive_path):
    first = NOW - timedelta(days=8)
    _save(archive_path, first, (0, 900), (1, 0))
    _save(archive_path, NOW, (0, 900), (1, 0), (1, 1300), (2, 2300))
    history = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == (TrophyPoint(first, 0), TrophyPoint(NOW, 1600))
    assert history.variation == TrophyVariation(delta=1600)
    assert history.first_complete_at == first
    assert history.latest == history.last_observation == TrophyPoint(NOW, 1600)


@pytest.mark.parametrize("second_prestige_trophies", [300, 1300, 2300])
def test_sums_the_same_prestige_total_from_each_counter_format(second_prestige_trophies):
    profile = {"brawlers": _brawlers((0, 950), (1, 420), (2, second_prestige_trophies), (None, 600))}
    assert prestige_trophy_total(profile) == 1720


def test_a_career_counter_uses_the_first_threshold_once_even_above_the_last_prestige():
    assert prestige_trophy_total({"brawlers": _brawlers((1, 1000), (3, 5116))}) == 4116


@pytest.mark.parametrize("profile", [
    {}, {"brawlers": None}, {"brawlers": [{}]}, {"brawlers": [None]},
    {"brawlers": _brawlers((None, 300))}, {"brawlers": _brawlers((1, None))},
    {"brawlers": _brawlers((0, 800)) * 2},
])
def test_incomplete_profiles_cannot_supply_a_total(archive_path, profile):
    save_account_prestige_trophies(archive_path, PLAYER, profile, recorded_at=NOW)
    history = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == ()
    assert history.latest is None
    assert history.first_complete_at is None
    assert history.last_observation == TrophyPoint(NOW, None)


def test_keeps_the_date_of_each_successful_collection_even_if_the_total_is_unchanged(archive_path):
    first = NOW - timedelta(days=2)
    _save(archive_path, first, *REFERENCE)
    _save(archive_path, NOW, *REFERENCE)
    _save(archive_path, NOW, *REFERENCE)
    history = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == (TrophyPoint(first, 1600), TrophyPoint(NOW, 1600))
    assert history.variation == TrophyVariation(delta=0, since=first)


def test_period_uses_complete_reference_points_and_keeps_incomplete_dates(archive_path):
    for age, measurements in (
        (40, ((1, 200),)), (12, ((1, 240),)), (9, ((None, 500),)),
        (5, ((1, 290),)), (2, ((1, 220),)), (1, ((None, 500),)),
    ):
        _save(archive_path, NOW - timedelta(days=age), *measurements)

    recent = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert [point.trophies for point in recent.points] == [240, None, 290, 220, None]
    assert recent.latest == TrophyPoint(NOW - timedelta(days=2), 220)
    assert recent.last_observation == TrophyPoint(NOW - timedelta(days=1), None)
    assert recent.variation == TrophyVariation(delta=-20)
    assert recent.first_complete_at == NOW - timedelta(days=40)

    full = read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert full.points[0] == TrophyPoint(NOW - timedelta(days=40), 200)
    assert full.variation == TrophyVariation(delta=20, since=full.first_complete_at)


def test_starts_at_the_first_complete_profile_without_rewriting_a_legacy_archive(archive_path, battlelog):
    save_battles(archive_path, PLAYER, battlelog["items"])
    before = archive_path.read_bytes()
    empty = read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert empty.latest is None and empty.last_observation is None
    assert archive_path.read_bytes() == before

    save_trophy_points(archive_path, PLAYER, {"trophies": 42000, "brawlers": _brawlers(*REFERENCE)})
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.execute("CREATE TABLE account_prestige_trophy_points (player_tag TEXT, recorded_at TEXT, trophies INTEGER)")
        connection.execute(
            "INSERT INTO account_prestige_trophy_points VALUES (?, ?, ?)",
            (PLAYER, (NOW - timedelta(days=8)).isoformat(), 1300),
        )

    def legacy_rows():
        with closing(sqlite3.connect(archive_path)) as connection:
            return (
                connection.execute("SELECT * FROM battles ORDER BY battle_key").fetchall(),
                connection.execute("SELECT * FROM account_trophy_points ORDER BY id").fetchall(),
                connection.execute("SELECT * FROM brawler_trophy_points ORDER BY id").fetchall(),
                connection.execute("SELECT * FROM account_prestige_trophy_points").fetchall(),
            )

    before = legacy_rows()
    assert read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW).points == ()
    first = NOW - timedelta(days=1)
    save_account_prestige_trophies(archive_path, PLAYER, {}, recorded_at=NOW - timedelta(days=2))
    _save(archive_path, first, *REFERENCE)
    history = read_account_prestige_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert history.points == (TrophyPoint(first, 1600),)
    assert history.first_complete_at == first
    assert history.variation == TrophyVariation(first_reading=True)
    _save(archive_path, NOW, *REFERENCE[:-1], (2, 320))
    recent = read_account_prestige_trophy_history(archive_path, PLAYER, now=NOW)
    assert recent.points == (TrophyPoint(first, 1600), TrophyPoint(NOW, 1620))
    assert recent.variation == TrophyVariation(delta=20, since=first)
    assert legacy_rows() == before


def test_collector_archives_complete_and_incomplete_profiles_without_extra_requests(archive_path, client_factory, profile):
    profile["brawlers"] = _brawlers((0, 950), (1, 420), (2, 300), (None, 600))
    profile["brawlers"][-1].pop("prestigeLevel")
    client, requests = client_factory()
    home = client.get("/local/tableau-de-bord")
    assert home.status_code == 200
    assert re.search(r"<p>Niveau de prestige</p>\s*<strong>—</strong>", home.text)
    first = read_account_prestige_trophy_history(archive_path, PLAYER, days=None)
    assert first.latest.trophies == 1720

    brawler = profile["brawlers"][2]
    brawler.pop("trophies")
    profile["brawlers"][-1]["prestigeLevel"] = 0
    refreshed = client.get("/local/tableau-de-bord?refresh=1")
    assert refreshed.status_code == 200
    assert re.search(r"<p>Niveau de prestige</p>\s*<strong>3</strong>", refreshed.text)
    incomplete = read_account_prestige_trophy_history(archive_path, PLAYER, days=None)
    assert incomplete.last_observation.trophies is None
    assert incomplete.latest == first.latest

    brawler["trophies"] = 320
    profile.pop("trophies")
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200
    complete = read_account_prestige_trophy_history(archive_path, PLAYER, days=None)
    assert [point.trophies for point in complete.points] == [1720, None, 1740]
    assert complete.variation == TrophyVariation(delta=20, since=first.latest.recorded_at)
    assert len(requests) == 6


def test_prestige_view_keeps_the_period_and_displays_only_complete_totals_as_points(
    archive_path, client_factory, monkeypatch
):
    now = datetime.now(timezone.utc)
    first, missing, last = (now.replace(hour=12) - timedelta(days=age) for age in (38, 17, 1))
    save_trophy_points(archive_path, PLAYER, {"trophies": 42000})
    _save(archive_path, first, *REFERENCE)
    earlier = missing - timedelta(hours=2)
    _save(archive_path, earlier, *REFERENCE[:-1], (2, 340))
    _save(archive_path, missing, (None, 300))
    _save(archive_path, last, *REFERENCE[:-1], (2, 320))
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()

    account = client.get("/local/trophees?period=30")
    assert 'href="?period=30" aria-current="page">Trophées du compte</a>' in account.text
    assert 'href="?series=prestige&amp;period=30">Trophées de prestige</a>' in account.text
    assert '<dd>42\u202f000</dd>' in account.text

    response = client.get("/local/trophees?series=prestige&period=30")
    assert response.status_code == 200
    assert 'href="?series=prestige&amp;period=30" aria-current="page">Trophées de prestige</a>' in response.text
    assert 'href="?series=prestige&amp;period=30" aria-current="page">30 jours</a>' in response.text
    assert 'href="?series=prestige&amp;period=all">Tout le suivi</a>' in response.text
    assert 'href="?period=30">Trophées du compte</a>' in response.text
    assert "Courbe des trophées de prestige" in response.text
    assert "Dernier total complet" in response.text
    assert '<dd>1\u202f620</dd>' in response.text
    assert '<strong class="positive">+20 trophées</strong>' in response.text
    assert f'Premier relevé complet le <time datetime="{first.isoformat()}">' in response.text
    assert '<td>Relevé incomplet</td>' in response.text
    assert '<line class="chart-gap"' in response.text
    assert response.text.count('<circle class="chart-point"') == 2
    assert '<polyline class="chart-line"' not in response.text
    assert f'<time datetime="{earlier.isoformat()}">' in response.text
    assert "<td>1\u202f640</td>" in response.text
    assert "Voir les relevés (4)" in response.text
    assert requests == []


def test_prestige_view_keeps_the_dated_last_complete_zero_after_an_incomplete_reading(
    archive_path, client_factory, monkeypatch,
):
    first = datetime.now(timezone.utc) - timedelta(days=3)
    last = first + timedelta(days=1)
    _save(archive_path, first, (0, 900))
    _save(archive_path, last, (None, 300))
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()
    home = client.get("/local/tableau-de-bord")
    assert re.search(r"<p>Niveau de prestige</p>\s*<strong>—</strong>", home.text)
    response = client.get("/local/trophees?series=prestige")
    assert response.status_code == 200
    assert "Dernier relevé incomplet" in response.text
    assert f'<time datetime="{last.isoformat()}">{last.astimezone(PARIS):%d/%m/%Y à %H:%M:%S}</time>' in response.text
    assert '<dd>0</dd>' in response.text
    assert f'<time datetime="{first.isoformat()}">{first.astimezone(PARIS):%d/%m/%Y à %H:%M:%S}</time>' in response.text
    assert "Premier relevé" in response.text
    assert requests == []


def test_prestige_history_waits_for_a_complete_profile_when_only_legacy_data_is_available(archive_path, client_factory):
    save_trophy_points(archive_path, PLAYER, {"trophies": 42000, "brawlers": _brawlers(*REFERENCE)})
    client, requests = client_factory()
    response = client.get("/local/trophees?series=prestige")
    assert response.status_code == 200
    assert "Aucun relevé complet de trophées de prestige" in response.text
    assert "La courbe corrigée commencera au premier relevé exploitable." in response.text
    assert '<svg class="trophy-chart"' not in response.text
    assert requests == []
