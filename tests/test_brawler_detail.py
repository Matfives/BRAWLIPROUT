import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from html import unescape

import pytest

from app.battle_archive import save_battles
from app.presentation import PARIS

PLAYER = "#2ABC123"
SHELLY = 16000000
COLT = 16000001


def _insert_shelly_history(path, points):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executemany(
            """
            INSERT INTO brawler_trophy_points (player_tag, brawler_id, recorded_at, trophies, prestige)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (PLAYER, SHELLY, date.isoformat(timespec="microseconds"), trophies, prestige)
                for date, trophies, prestige in points
            ],
        )


def test_navigation_and_periods_preserve_filters_without_new_api_requests(client_factory, archive_path):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    now = datetime.now(timezone.utc)
    dates = [now - timedelta(days=days) for days in (60, 33, 9, 2)]
    _insert_shelly_history(archive_path, list(zip(dates, (700, 740, 776, 790), (1, 1, 1, 1))))

    roster = client.get("/local/brawlers", params={"q": "ShEl", "sort": "prestige"})
    assert roster.status_code == 200
    assert "Spike" not in roster.text
    link = re.search(r'aria-label="Voir la fiche de Shelly" href="([^"]+)"', roster.text)
    assert link is not None
    assert unescape(link[1]) == f"/local/brawlers/{SHELLY}?q=ShEl&sort=prestige"

    detail = client.get(unescape(link[1]))
    assert detail.status_code == 200
    assert detail.headers["cache-control"] == "no-store"
    assert '<h1><span>Shelly</span></h1>' in detail.text
    assert "<dt>Trophées actuels</dt><dd>800</dd>" in detail.text
    assert "<dt>Prestige</dt><dd>1</dd>" in detail.text
    assert "<dt>Série de victoires actuelle</dt><dd>0</dd>" in detail.text
    assert "<dt>Record de série</dt><dd>9</dd>" in detail.text
    assert 'aria-current="page">7 jours</a>' in detail.text
    assert "+24 trophées" in detail.text
    assert "Voir les relevés (3)" in detail.text

    for label, amount, count in (("30 jours", "+60", 4), ("Tout le suivi", "+100", 5)):
        period_link = re.search(rf'href="(\?[^"]+)">{label}</a>', detail.text)
        assert period_link is not None
        period_page = client.get(f"/local/brawlers/{SHELLY}" + unescape(period_link[1]))
        assert period_page.status_code == 200
        assert f'aria-current="page">{label}</a>' in period_page.text
        assert f"{amount} trophées" in period_page.text
        assert f"Voir les relevés ({count})" in period_page.text
        back = re.search(r'href="([^"]+)">Retour aux brawlers</a>', period_page.text)
        assert back is not None
        restored = client.get(unescape(back[1]))
        assert 'name="q" value="ShEl"' in restored.text
        assert '<option value="prestige" selected>' in restored.text
    assert len(requests) == 2


@pytest.mark.parametrize("brawler_id", ["12345", "inconnu", "0"])
def test_unknown_brawler_returns_a_french_404_with_a_link_to_the_list(client_factory, brawler_id):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    response = client.get(f"/local/brawlers/{brawler_id}", params={"q": "col", "sort": "progression"})

    assert response.status_code == 404
    assert '<html lang="fr">' in response.text
    assert "Brawler introuvable" in response.text
    assert 'href="/local/brawlers?q=col&amp;sort=progression">Retour aux brawlers</a>' in response.text
    assert len(requests) == 2


def test_single_point_is_drawn_with_its_date_and_missing_statistics_stay_unknown(client_factory, archive_path):
    client, _ = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    recorded_at = "2024-11-08T10:23:00.000000+00:00"
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.execute("UPDATE brawler_trophy_points SET recorded_at = ? WHERE brawler_id = 16000005", (recorded_at,))

    response = client.get("/local/brawlers/16000005")

    assert response.status_code == 200
    assert '<dd><span class="muted">—</span></dd>' in response.text
    assert "Suivi commencé" in response.text
    assert response.text.count('<circle class="chart-point"') == 1
    assert "<polyline" not in response.text
    assert ">08/11/2024 11:23</text>" in response.text
    assert f'<time datetime="{datetime.fromisoformat(recorded_at).isoformat()}">08/11/2024 à 11:23:00</time>' in response.text


def test_trophy_curve_is_split_at_the_observed_prestige_reset(client_factory, archive_path):
    client, _ = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    now = datetime.now(timezone.utc)
    reset = now - timedelta(days=2)
    _insert_shelly_history(archive_path, [
        (now - timedelta(days=9), 990, 0),
        (now - timedelta(days=5), 998, 0),
        (reset, 20, 1),
    ])

    response = client.get(f"/local/brawlers/{SHELLY}")
    assert response.status_code == 200
    assert "Passage au prestige 1" in response.text
    assert f"{reset.astimezone(PARIS):%d/%m/%Y à %H:%M:%S} · 20 trophées · Passage au prestige 1" in response.text
    assert '<line class="chart-reset"' in response.text
    points = re.findall(r'<circle class="chart-point[^"]*" cx="([^"]+)" cy="([^"]+)"', response.text)
    segments = re.findall(r'<polyline class="chart-line" points="([^"]+)"', response.text)
    assert len(points) == 4
    assert segments == [" ".join(f"{x},{y}" for x, y in segment) for segment in (points[:2], points[2:])]


def test_detail_shows_archive_results_and_the_match_trophy_change_for_duels(client_factory, archive_path, profile):
    profile["brawlers"].append({"id": COLT, "name": "COLT", "trophies": 760})
    client, requests = client_factory()
    home = client.get("/local/tableau-de-bord")
    assert home.status_code == 200
    assert "Carte de duel" not in home.text
    save_battles(archive_path, PLAYER, [
        {
            "battleTime": "20261204T170000.000Z",
            "event": {"mode": "duels", "map": "Carte de duel"},
            "battle": {"type": "ranked", "result": "victory", "trophyChange": 9, "players": [
                {"tag": "#OTHER", "brawlers": [{"id": COLT}]},
                {"tag": "2abc123", "brawlers": [{"id": SHELLY}, {"id": COLT, "trophyChange": 3}, {"id": 16000005}]},
            ]},
        },
        {
            "battleTime": "20261204T180000.000Z",
            "event": {"mode": "duels", "map": "Seulement chez l’adversaire"},
            "battle": {"type": "ranked", "result": "defeat", "trophyChange": -8, "players": [
                {"tag": "#OTHER", "brawlers": [{"id": COLT}]},
                {"tag": PLAYER, "brawlers": [{"id": SHELLY}, {"id": 16000005}]},
            ]},
        },
    ])

    response = client.get(f"/local/brawlers/{COLT}")

    assert response.status_code == 200
    assert "1 partie à trophées archivée" in response.text
    assert "Survivant solo (Showdown)" in response.text and "3e place" in response.text
    assert "Skull Creek" in response.text and "04/12/2026<span>18:00" in response.text
    assert "<strong>Duels</strong><span>Carte de duel</span>" in response.text
    assert '>Victoire</span>' in response.text
    assert '>+9</span>' in response.text and "Variation du match" in response.text
    assert "Seulement chez l’adversaire" not in response.text
    assert response.text.index("Skull Creek") < response.text.index("Carte de duel")
    assert len(requests) == 2


def test_detail_counts_trophy_battles_across_all_periods_and_keeps_recent_ranked_matches(
    client_factory, profile, battlelog, monkeypatch,
):
    profile["brawlers"].append({"id": COLT, "name": "COLT", "trophies": 760})
    now = datetime.now(timezone.utc)
    colt = {"tag": "2abc123", "brawler": {"id": COLT}}

    def match(date, map_name, battle_type, teams):
        return {
            "battleTime": date.isoformat(),
            "event": {"id": 15000132, "mode": "brawlBall", "map": map_name},
            "battle": {"type": battle_type, "trophyChange": 8, "result": "victory", "teams": teams},
        }

    trophy_matches = [
        match(now - timedelta(days=60, minutes=minute), f"Carte à trophées {minute}", "ranked", [[colt]])
        for minute in range(12)
    ]
    del trophy_matches[-1]["event"]
    del trophy_matches[-1]["battle"]["result"]
    trophy_matches[0]["battle"]["trophyChange"] = 0
    ranked_matches = [
        match(now - timedelta(minutes=minute), f"Carte classée {minute}", battle_type, [[colt]])
        for minute, battle_type in enumerate(("soloRanked", "teamRanked", "soloRanked"))
    ]
    rival_match = match(now, "Colt chez l’adversaire", "ranked", [
        [{"tag": "#OTHER", "brawler": {"id": COLT}}],
        [{"tag": PLAYER, "brawler": {"id": SHELLY}}],
    ])
    battlelog["items"] = [*trophy_matches, *ranked_matches, rival_match]

    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    monkeypatch.delenv("BRAWL_API_TOKEN")
    for period in ("7", "30", "all"):
        response = client.get(f"/local/brawlers/{COLT}", params={"period": period})
        assert response.status_code == 200
        assert "12 parties à trophées archivées" in response.text
        assert response.text.count('<li class="battle-row">') == 10
        assert all(f"Carte classée {index}" in response.text for index in range(3))
        assert "Colt chez l’adversaire" not in response.text
    assert len(requests) == 2


@pytest.mark.parametrize("corruption", ["database", "payload"])
def test_detail_reports_an_unreadable_battle_archive(client_factory, archive_path, corruption):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    if corruption == "database":
        archive_path.write_bytes(b"archive illisible")
    else:
        with closing(sqlite3.connect(archive_path)) as connection, connection:
            connection.execute("UPDATE battles SET payload = ?", ("{",))

    response = client.get(f"/local/brawlers/{SHELLY}")

    assert response.status_code == 200
    assert "Parties à trophées archivées · Donnée indisponible" in response.text
    assert "Archive des parties indisponible" in response.text
    assert '<h1><span>Shelly</span></h1>' in response.text
    assert len(requests) == 2


def test_detail_handles_empty_histories_and_an_unknown_period(client_factory, profile):
    profile["brawlers"].append({"id": 16000081, "name": "MICO"})
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200

    response = client.get("/local/brawlers/16000081?period=inconnue")

    assert response.status_code == 200
    assert "Aucun relevé de trophées" in response.text
    assert "Aucune partie archivée avec ce brawler" in response.text
    assert "0 partie à trophées archivée" in response.text
    assert 'aria-current="page">7 jours</a>' in response.text
    assert len(requests) == 2


def test_detail_explains_the_absence_of_a_cached_profile(client_factory):
    client, requests = client_factory()
    response = client.get(f"/local/brawlers/{SHELLY}")

    assert response.status_code == 503
    assert "Aucun profil disponible" in response.text
    assert 'href="/local/brawlers">Retour aux brawlers</a>' in response.text
    assert requests == []
