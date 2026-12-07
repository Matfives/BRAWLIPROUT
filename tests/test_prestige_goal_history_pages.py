import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from html import unescape

from app.prestige_goals import mark_reached_goals, save_prestige_goal
from app.presentation import PARIS
from app.trophy_history import SCHEMA

PLAYER = "#2ABC123"
SHELLY, COLT, BULL, SPIKE, JESSIE = 16000000, 16000001, 16000002, 16000005, 16000007


def _insert_history(path, brawler_id, points, *, player=PLAYER):
    with closing(sqlite3.connect(path)) as connection, connection:
        for statement in SCHEMA:
            connection.execute(statement)
        connection.executemany(
            "INSERT INTO brawler_trophy_points (player_tag, brawler_id, recorded_at, trophies, prestige) "
            "VALUES (?, ?, ?, ?, ?)",
            [(player, brawler_id, date.isoformat(timespec="microseconds"), trophies, prestige)
             for date, trophies, prestige in points],
        )


def test_summary_counts_two_of_five_goals_and_reads_the_timelines_together(client_factory, archive_path, monkeypatch):
    client, requests = client_factory()
    now = datetime.now(timezone.utc)
    for brawler_id, name, target in (
        (SHELLY, "SHELLY", 1), (COLT, "COLT", 2), (BULL, "BULL", 3), (SPIKE, "SPIKE", 1), (JESSIE, "JESSIE", 1),
    ):
        save_prestige_goal(archive_path, PLAYER, brawler_id, name, target)
    save_prestige_goal(archive_path, "#OTHER", SHELLY, "SHELLY", 5)
    mark_reached_goals(archive_path, PLAYER, {"brawlers": [{"id": COLT, "prestigeLevel": 2}]})
    _insert_history(archive_path, SHELLY, [(now - timedelta(days=8), 990, 0), (now, 10, 1)])
    start = now - timedelta(days=3)
    _insert_history(archive_path, BULL, [(start, 210, 1), (now, 190, 1)])
    _insert_history(archive_path, SPIKE, [(now, 1000, 0)])
    _insert_history(archive_path, JESSIE, [(now, 430, 0)])

    queries = []
    open_sqlite = sqlite3.connect

    def trace_query(*args, **kwargs):
        connection = open_sqlite(*args, **kwargs)
        connection.set_trace_callback(queries.append)
        return connection

    monkeypatch.setattr(sqlite3, "connect", trace_query)
    response = client.get("/local/objectifs")
    assert response.status_code == 200
    assert "<strong>2 objectifs atteints sur 5</strong> · 40 %" in response.text
    assert response.text.count(">Atteint</span>") == 2
    assert "Seuil atteint · prestige à confirmer" in response.text
    assert '<strong class="positive">+20 trophées</strong>' in response.text
    assert '<strong class="negative">−20 trophées</strong>' in response.text
    assert f"depuis le {start.astimezone(PARIS):%d/%m/%Y}" in response.text
    assert "Premier relevé" in response.text
    assert "Variation indisponible" in response.text
    assert 'href="/local/brawlers/16000000?view=cumul#historique-trophees">Voir l’évolution</a>' in response.text
    assert sum("FROM brawler_trophy_points" in query for query in queries) == 1
    assert requests == []


def test_empty_goals_offer_the_roster_even_if_another_player_has_a_goal(client_factory, archive_path):
    save_prestige_goal(archive_path, "#OTHER", SHELLY, "SHELLY", 1)
    client, requests = client_factory()
    response = client.get("/local/objectifs")
    assert response.status_code == 200
    assert "Aucun objectif de prestige" in response.text
    assert 'href="/local/brawlers">Mes brawlers</a>' in response.text
    assert 'class="goal-summary"' not in response.text
    assert requests == []


def test_cumulative_chart_keeps_gaps_periods_and_history_when_the_target_changes(client_factory, archive_path):
    client, requests = client_factory()
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    now = datetime.now(timezone.utc)
    _insert_history(archive_path, SHELLY, [
        (now - timedelta(days=12), 800, 0),
        (now - timedelta(days=8), 990, 0),
        (now - timedelta(days=6), 998, 0),
        (now - timedelta(days=5), 15, None),
        (now - timedelta(days=4), 10, 1),
        (now - timedelta(days=1), 21, 1),
    ])
    url = f"/local/brawlers/{SHELLY}"
    params = {"view": "cumul", "q": "shel", "sort": "prestige"}
    response = client.get(url, params=params)
    assert response.status_code == 200
    assert "Courbe des trophées cumulés de Shelly" in response.text
    assert "Cible actuelle · Prestige 2 (2\u202f000 trophées cumulés)" in response.text
    assert '<line class="chart-gap"' in response.text
    assert "<td>Indisponible</td>" in response.text
    assert '<strong class="positive">+31 trophées</strong>' in response.text
    assert "Voir les relevés (5)" in response.text
    assert '<a href="/local/brawlers?q=shel&amp;sort=prestige">Retour aux brawlers</a>' in response.text

    points = re.findall(r'<circle class="chart-point" cx="([^"]+)" cy="([^"]+)"', response.text)
    segments = re.findall(r'<polyline class="chart-line" points="([^"]+)"', response.text)
    assert len(points) == 4
    assert segments == [" ".join(f"{x},{y}" for x, y in segment) for segment in (points[:2], points[2:])]
    for label in ("30 jours", "Tout le suivi"):
        link = re.search(rf'href="(\?[^\"]+)"[^>]*>{label}</a>', response.text)
        period_page = client.get(url + unescape(link[1]))
        assert f'aria-current="page">{label}</a>' in period_page.text
        assert "Courbe des trophées cumulés de Shelly" in period_page.text
        assert "Voir les relevés (6)" in period_page.text

    raw = client.get(url)
    assert "Courbe des trophées de Shelly" in raw.text
    assert 'class="chart-target"' not in raw.text
    assert "Remise à zéro lors d’un passage de prestige" in raw.text

    def archived_points():
        with closing(sqlite3.connect(archive_path)) as connection:
            return connection.execute("SELECT * FROM brawler_trophy_points ORDER BY id").fetchall()

    before = archived_points()
    edited = client.post(f"/local/objectifs/{SHELLY}", data={"target_prestige": "3"}, follow_redirects=False)
    assert edited.status_code == 303
    updated = client.get(url, params=params)
    assert "Cible actuelle · Prestige 3 (3\u202f000 trophées cumulés)" in updated.text
    target_y = r'<line class="chart-target" [^>]+y1="([^"]+)"'
    assert re.search(target_y, response.text)[1] != re.search(target_y, updated.text)[1]
    assert '<strong class="positive">+31 trophées</strong>' in updated.text
    assert archived_points() == before
    assert requests == []


def test_cumulative_view_handles_an_archive_without_interpretable_points(client_factory, archive_path):
    client, requests = client_factory()
    save_prestige_goal(archive_path, PLAYER, SPIKE, "SPIKE", 1)
    _insert_history(archive_path, SPIKE, [(datetime.now(timezone.utc), 798, None)])
    response = client.get(f"/local/brawlers/{SPIKE}?view=cumul")
    assert response.status_code == 200
    assert "Variation indisponible" in response.text
    assert "Aucun relevé interprétable sur cette période" in response.text
    assert "Voir les relevés (1)" in response.text
    assert '<svg class="trophy-chart"' not in response.text
    assert requests == []
