import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.account_prestige_trophies import save_account_prestige_trophies
from app.presentation import PARIS, prestige_level_total
from app.trophy_history import (
    AccountTrophyHistory,
    TrophyPoint,
    TrophyVariation,
    read_account_trophy_history,
    save_trophy_points,
)

PLAYER = "#2ABC123"
NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def _seed(path, points):
    # Le collecteur crée la table actuelle, puis le test y place des dates déterministes.
    save_trophy_points(path, PLAYER, {"trophies": 0})
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DELETE FROM account_trophy_points")
        connection.executemany(
            "INSERT INTO account_trophy_points (player_tag, recorded_at, trophies) VALUES (?, ?, ?)",
            [(tag, date.isoformat(timespec="microseconds"), trophies) for tag, date, trophies in points],
        )


def test_full_history_keeps_only_the_actual_observations_and_the_net_change(archive_path):
    first, peak, last = (NOW - timedelta(days=age) for age in (63, 21, 1))
    _seed(archive_path, [(PLAYER, peak, 40080), (PLAYER, last, 40050), (PLAYER, first, 40000)])
    before = archive_path.read_bytes()

    history = read_account_trophy_history(archive_path, PLAYER, days=None, now=NOW)
    assert history.points == (TrophyPoint(first, 40000), TrophyPoint(peak, 40080), TrophyPoint(last, 40050))
    assert history.latest == TrophyPoint(last, 40050)
    assert history.variation == TrophyVariation(delta=50, since=first)
    assert archive_path.read_bytes() == before


@pytest.mark.parametrize("days, reference_age, delta", [(7, 9, -30), (30, 30, 110), (None, 65, 1010)])
def test_period_uses_the_most_recent_reference_at_or_before_its_start(archive_path, days, reference_age, delta):
    _seed(archive_path, [
        (PLAYER, NOW - timedelta(days=age), trophies)
        for age, trophies in ((65, 39000), (41, 39700), (30, 39900), (12, 40000), (9, 40040), (1, 40010))
    ])

    history = read_account_trophy_history(archive_path, PLAYER, days=days, now=NOW)
    reference = NOW - timedelta(days=reference_age)
    assert history.points[0].recorded_at == reference
    assert history.latest == TrophyPoint(NOW - timedelta(days=1), 40010)
    assert history.variation == TrophyVariation(delta=delta, since=reference if days is None else None)


def test_short_tracking_uses_the_first_observed_date_and_a_single_point_has_its_own_state(archive_path):
    first, last = NOW - timedelta(days=4), NOW - timedelta(days=2)
    _seed(archive_path, [(PLAYER, first, 40000)])
    first_history = read_account_trophy_history(archive_path, PLAYER, now=NOW)
    assert first_history.latest == TrophyPoint(first, 40000)
    assert first_history.variation == TrophyVariation(first_reading=True)

    _seed(archive_path, [(PLAYER, first, 40000), (PLAYER, last, 40080)])
    history = read_account_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.variation == TrophyVariation(delta=80, since=first)


def test_old_history_with_no_distinct_observation_in_the_period_keeps_the_last_total(archive_path):
    first, last = NOW - timedelta(days=20), NOW - timedelta(days=12)
    _seed(archive_path, [(PLAYER, first, 40000), (PLAYER, last, 40050)])
    history = read_account_trophy_history(archive_path, PLAYER, now=NOW)
    assert history.points == (TrophyPoint(last, 40050),)
    assert history.variation == TrophyVariation()


def test_history_is_scoped_to_the_normalized_player_tag(archive_path):
    first, last = NOW - timedelta(days=8), NOW - timedelta(days=1)
    _seed(archive_path, [(PLAYER, first, 40000), ("#OTHER", first, 90000), (PLAYER, last, 40020), ("#OTHER", last, 89900)])

    assert read_account_trophy_history(archive_path, " 2abc123 ", now=NOW).variation.delta == 20
    assert read_account_trophy_history(archive_path, "#OTHER", now=NOW).variation.delta == -100
    assert read_account_trophy_history(archive_path, "#UNKNOWN", now=NOW) == AccountTrophyHistory()


def test_missing_file_or_table_returns_an_empty_history_without_writing(archive_path):
    assert read_account_trophy_history(archive_path, PLAYER, now=NOW) == AccountTrophyHistory()
    assert not archive_path.exists()
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.execute("CREATE TABLE battles (player_tag TEXT)")
    before = archive_path.read_bytes()
    assert read_account_trophy_history(archive_path, PLAYER, now=NOW) == AccountTrophyHistory()
    assert archive_path.read_bytes() == before


def test_account_page_renders_real_points_and_periods_without_the_api_token(archive_path, client_factory, monkeypatch):
    now = datetime.now(timezone.utc)
    first, peak, last = (now - timedelta(days=age) for age in (42, 18, 2))
    _seed(archive_path, [(PLAYER, first, 40000), (PLAYER, peak, 40080), (PLAYER, last, 40050)])
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()

    recent = client.get("/local/trophees")
    assert recent.status_code == 200
    assert recent.headers["cache-control"] == "no-store"
    assert "Évolution du compte — BRAWLIPROUT" in recent.text
    assert 'href="?period=7" aria-current="page">7 jours</a>' in recent.text
    assert '<strong class="negative">−30 trophées</strong>' in recent.text
    assert recent.text.count('<circle class="chart-point"') == 2
    assert '<dd>40\u202f050</dd>' in recent.text
    assert f'<time datetime="{last.isoformat()}">{last.astimezone(PARIS):%d/%m/%Y à %H:%M:%S}</time>' in recent.text
    assert peak.isoformat() in recent.text
    assert first.isoformat() not in recent.text

    for period, label in (("30", "30 jours"), ("all", "Tout le suivi")):
        response = client.get(f"/local/trophees?period={period}")
        assert f'href="?period={period}" aria-current="page">{label}</a>' in response.text
        assert '<strong class="positive">+50 trophées</strong>' in response.text
        assert "Courbe des trophées du compte" in response.text
        assert response.text.count('<circle class="chart-point"') == 3
        assert "Voir les relevés (3)" in response.text
        for date, total in ((first, "40\u202f000"), (peak, "40\u202f080"), (last, "40\u202f050")):
            assert f"{date.astimezone(PARIS):%d/%m/%Y à %H:%M:%S} · {total} trophées" in response.text
            assert f"<td>{total}</td>" in response.text
        assert "Passage de prestige" not in response.text
    assert f"depuis le {first.astimezone(PARIS):%d/%m/%Y}" in response.text
    assert requests == []


@pytest.mark.parametrize("series", ["account", "prestige"])
def test_account_charts_plot_the_last_observation_per_paris_day(archive_path, client_factory, series):
    # Minuit à Paris, puis passage à l’heure d’été et deux jours sans relevé.
    first = datetime(2026, 3, 28, 15, tzinfo=timezone.utc)
    last_on_saturday = first.replace(hour=22, minute=55)
    sunday = last_on_saturday + timedelta(minutes=10)
    wednesday = datetime(2026, 3, 31, 22, 5, tzinfo=timezone.utc)
    points = [(first, 210), (last_on_saturday, 230), (sunday, 220), (wednesday, 250)]
    if series == "prestige":
        for date, trophies in points:
            profile = {"brawlers": [{"id": 16000001, "prestigeLevel": 1, "trophies": trophies}]}
            save_account_prestige_trophies(archive_path, PLAYER, profile, recorded_at=date)
    else:
        _seed(archive_path, [(PLAYER, date, trophies) for date, trophies in points])
    stored = archive_path.read_bytes()
    client, requests = client_factory()

    response = client.get("/local/trophees", params={"series": series, "period": "all"})
    assert response.status_code == 200
    chart = response.context["chart"]
    assert [entry["point"] for entry in chart["points"]] == [TrophyPoint(*point) for point in points[1:]]
    left, middle, right = [entry["x"] for entry in chart["points"]]
    assert (right - middle) == pytest.approx(3 * (middle - left))
    assert [label for _, label in chart["x_ticks"]] == ["28/03/2026", "29/03/2026", "01/04/2026"]
    assert "Voir les relevés (4)" in response.text
    assert f'<time datetime="{first.isoformat()}">' in response.text
    assert "<td>210</td>" in response.text
    assert response.context["history"].variation.delta == 40
    assert archive_path.read_bytes() == stored
    assert requests == []


@pytest.mark.parametrize(("profile", "expected"), [
    (None, None), ({}, None), ({"brawlers": []}, 0),
    ({"brawlers": [{"prestigeLevel": 0}, {"prestigeLevel": 0}]}, 0),
    ({"brawlers": [{"prestigeLevel": 2}, {"prestigeLevel": 4}]}, 6),
    ({"brawlers": [{"prestigeLevel": 2}, {}]}, None),
    ({"brawlers": [{"prestigeLevel": True}]}, None),
])
def test_profile_prestige_level_requires_known_levels(profile, expected):
    assert prestige_level_total(profile) == expected


def test_account_page_handles_an_empty_archive_then_a_first_reading(archive_path, client_factory):
    client, requests = client_factory()
    empty = client.get("/local/trophees")
    assert empty.status_code == 200
    assert "Aucun relevé de trophées" in empty.text
    assert 'class="trophy-chart"' not in empty.text
    assert not archive_path.exists()

    _seed(archive_path, [(PLAYER, datetime.now(timezone.utc), 40000)])
    first = client.get("/local/trophees?period=inconnue")
    assert '<dd>40\u202f000</dd>' in first.text
    assert "Premier relevé" in first.text
    assert 'href="?period=7" aria-current="page">7 jours</a>' in first.text
    assert first.text.count('<circle class="chart-point"') == 1
    assert "Voir les relevés (1)" in first.text
    assert "<polyline" not in first.text
    assert requests == []


def test_dashboard_links_the_trophy_total_to_the_local_history(client_factory):
    client, requests = client_factory()
    home = client.get("/local/tableau-de-bord")
    assert home.status_code == 200
    link = home.text.split('<a class="trophy-history-link" href="/local/trophees">', 1)[1].split("</a>", 1)[0]
    assert '<strong>42\u202f137</strong>' in link
    assert "Évolution du compte" in link
    assert len(requests) == 2

    history = client.get("/local/trophees")
    assert '<dd>42\u202f137</dd>' in history.text
    assert 'href="/local/tableau-de-bord">Retour au tableau de bord</a>' in history.text
    assert len(requests) == 2
