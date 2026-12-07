import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import partial

import pytest

from app import main
from app.battle_archive import save_battles
from app.battle_stats import BattleResults
from app.trophy_history import SCHEMA
from app.weekly_brawler_gains import read_weekly_brawler_gains

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
PLAYER, OTHER = "#2ABC123", "#OTHER"
SHELLY, COLT, SPIKE, BULL, NITA, CROW = 16000000, 16000001, 16000005, 16000002, 16000008, 16000012


def _save_history(path, player_tag, histories, *, now=NOW):
    rows = [
        (player_tag, brawler_id, name, (now - timedelta(days=age)).isoformat(), trophies, prestige)
        for brawler_id, (name, points) in histories.items()
        for age, trophies, prestige in points
    ]
    with closing(sqlite3.connect(path)) as connection, connection:
        for statement in SCHEMA:
            connection.execute(statement)
        connection.executemany(
            """
            INSERT INTO brawler_trophy_points (player_tag, brawler_id, brawler_name, recorded_at, trophies, prestige)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows,
        )


def _match(date, result, *, brawler=None, kind="ranked", player_tag=PLAYER):
    return {
        "battleTime": date.isoformat() if date is not None else None,
        "event": {"id": 15000132, "mode": "brawlBall", "map": "Center Stage"},
        "battle": {
            "type": kind, "result": result, "trophyChange": 8,
            "teams": [[{"tag": player_tag, "brawler": brawler if brawler is not None else {"id": COLT}}]],
        },
    }


@pytest.fixture
def weekly_archive(archive_path):
    _save_history(archive_path, PLAYER, {
        COLT: ("COLT", [(10, 970, 0), (7, 990, 0), (1, 10, 1), (-1, 190, 1)]),
        CROW: ("CROW", [(8, 1420, 1), (2, 1436, 1)]),
        SPIKE: ("SPIKE", [(9, 650, 0), (1, 666, 0)]),
        NITA: ("NITA", [(4, 740, 0), (1, 752, 0)]),
        SHELLY: ("SHELLY", [(8, 600, 0), (1, 607, 0)]),
        BULL: ("BULL", [(8, 600, 0), (1, 603, 0)]),
        16000015: ("PIPER", [(1, 997, 0)]),
        16000026: ("BIBI", [(8, 600, 0), (1, 599, 0)]),
        16000081: ("MICO", [(8, 300, 0), (1, 300, 0)]),
    })
    _save_history(archive_path, OTHER, {COLT: ("COLT", [(8, 500, 0), (1, 900, 0)])})
    cutoff = NOW - timedelta(days=7)
    duel = {
        "battleTime": (NOW - timedelta(days=1)).isoformat(),
        "event": {"mode": "duels", "map": "No Surrender"},
        "battle": {"type": "ranked", "trophyChange": 8, "result": "victory", "players": [
            {"tag": OTHER, "brawlers": [{"id": SHELLY}]},
            {"tag": "2abc123", "brawlers": [{"id": COLT}, {"name": "Colt"}, {"id": SPIKE}]},
        ]},
    }
    opposing_colt = _match(NOW - timedelta(hours=5), "defeat", brawler={"id": SPIKE})
    opposing_colt["battle"]["teams"].insert(0, [{"tag": OTHER, "brawler": {"id": COLT}}])
    showdown = _match(NOW - timedelta(days=3), None)
    showdown["event"]["mode"] = "soloShowdown"
    showdown["battle"]["players"] = showdown["battle"].pop("teams")[0]
    showdown["battle"]["rank"] = 1
    save_battles(archive_path, PLAYER, [
        _match(cutoff, "victory", brawler={"name": " COLT "}), _match(NOW, "victory"), duel,
        _match(NOW - timedelta(days=2), "defeat"), showdown,
        _match(NOW - timedelta(hours=3), "draw", brawler={"id": SHELLY}),
        _match(NOW - timedelta(days=6), "victory", brawler={"id": NITA}),
        _match(NOW - timedelta(hours=4), "victory", kind="soloRanked"),
        _match(cutoff - timedelta(microseconds=1), "victory"),
        _match(NOW + timedelta(microseconds=1), "victory"), _match(None, "victory"), opposing_colt,
    ])
    shared = _match(NOW, "defeat", player_tag=OTHER)
    shared["battle"]["teams"].append([{"tag": PLAYER, "brawler": {"id": COLT}}])
    save_battles(archive_path, OTHER, [shared])
    return archive_path


def test_weekly_top_uses_cumulative_gain_and_two_grouped_reads(weekly_archive, monkeypatch):
    queries = []
    connect = sqlite3.connect

    def trace(*args, **kwargs):
        assert "mode=ro" in args[0]
        connection = connect(*args, **kwargs)
        connection.set_trace_callback(queries.append)
        return connection

    monkeypatch.setattr(sqlite3, "connect", trace)
    report = read_weekly_brawler_gains(weekly_archive, " 2abc123 ", now=NOW)
    assert len(queries) == 2
    assert report.has_comparison
    assert [(row.name, row.variation.delta) for row in report.rows] == [
        ("Colt", 20), ("Corbac", 16), ("Spike", 16), ("Nita", 12), ("Shelly", 7),
    ]
    colt, crow, spike, nita, shelly = report.rows
    assert colt.variation.since is None and nita.variation.since == NOW - timedelta(days=4)
    assert colt.results == BattleResults(victories=3, defeats=1, draws=0, unknown=1)
    assert colt.results.total == 5 and colt.results.winrate == 75
    assert spike.results == BattleResults(victories=1, defeats=1, draws=0, unknown=0)
    assert nita.results.total == 1  # Les matchs couvrent aussi les jours avant son premier relevé.
    assert shelly.results.total == 1 and shelly.results.winrate is None
    assert crow.results.total == 0 and crow.results.winrate is None


def test_weekly_gains_and_match_counts_are_scoped_to_the_archived_tag(weekly_archive):
    other, = read_weekly_brawler_gains(weekly_archive, "other", now=NOW).rows
    assert other.brawler_id == COLT and other.variation.delta == 400
    assert other.results == BattleResults(victories=0, defeats=1, draws=0, unknown=0)


def test_home_renders_weekly_gains_from_sqlite_with_only_a_tag(client_factory, weekly_archive, monkeypatch):
    monkeypatch.delenv("BRAWL_API_TOKEN")
    monkeypatch.setattr(main, "read_weekly_brawler_gains", partial(read_weekly_brawler_gains, now=NOW))
    client, requests = client_factory()
    page = client.get("/local/tableau-de-bord")
    section = page.text.split('aria-labelledby="weekly-brawler-gains-title">', 1)[1].split("</section>", 1)[0]
    assert page.status_code == 200 and section.count('class="weekly-gain-row"') == 5
    assert "Tes meilleurs gains sur 7 jours" in section
    assert 'src="/static/brawler-portraits/16000001.webp"' in section
    assert 'href="/local/brawlers/16000001">Colt</a>' in section
    assert "+20 trophées" in section and "5 parties · 75 % de victoires" in section
    assert "depuis le 03/12/2026" in section
    assert "1 partie · —" in section
    assert requests == []


def test_home_distinguishes_first_readings_from_comparable_gains_of_zero(client_factory, archive_path):
    client, requests = client_factory()
    assert "Pas encore de gain mesurable" in client.get("/local/tableau-de-bord").text
    _save_history(
        archive_path, PLAYER, {SHELLY: ("SHELLY", [(2, 800, 1)])}, now=datetime.now(timezone.utc),
    )
    assert "Aucun brawler n’a gagné de trophées" in client.get("/local/tableau-de-bord").text
    assert len(requests) == 2
