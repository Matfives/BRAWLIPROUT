"""Tests sur archive éphémère. Aucun démarrage de l'ordonnanceur du site."""

import json
import logging
import os
import secrets
import socket
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from app import discord_api, main, weekly
from app.account_prestige_trophies import CREATE_PRESTIGE_POINTS
from app.battle_archive import save_battles
from app.collection import CollectionResult, Collector
from app.ranked_history import save_ranked_profile
from app.trophy_history import SCHEMA

ROOT = Path(__file__).resolve().parents[1]
BASE = "/internal/discord/v1/"
TAG = "#2ABC123"
ROSTER = [(16000007, "Jessie", 991), (16000013, "Poco", 912), (16000005, "Spike", 1110)]


@pytest.fixture
def api(archive_path, monkeypatch, request):
    key = secrets.token_urlsafe(36)
    monkeypatch.setenv("BSTRACKER_API_TOKEN", key)
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "RETIRE")
    monkeypatch.setenv("BRAWL_RECAP_MIN_GAMES", "5")
    monkeypatch.setattr(discord_api, "requests", discord_api.deque())
    collector = Collector(archive_path)
    original = main.app.state.collector
    main.app.state.collector = collector
    request.addfinalizer(lambda: setattr(main.app.state, "collector", original))
    now = datetime.now(UTC).replace(microsecond=0)
    for tag, name in [
        (TAG, "Nova"),
        ("#AUTRE", "Orion"),
        ("#NEUF", "Débutant"),
        ("#RETIRE", "Invisible"),
    ]:
        profile = {"tag": tag, "name": name, "email": "hidden@example.invalid"}
        if tag != "#NEUF":
            profile.update(
                trophies=45600 if tag == TAG else 38700,
                highestTrophies=46300,
                expLevel=185,
                soloVictories=600,
                duoVictories=212,
                club={"name": "Éclipse"},
                brawlers=[{"id": k, "name": n, "trophies": v} for k, n, v in ROSTER],
            )
            profile["3vs3Victories"] = 6050
        collector._latest[tag] = CollectionResult(profile=profile, fetched_at=now)

    def match(i):
        when = now - timedelta(minutes=60 * i)
        hero = ["Jessie", "Poco", "Spike"][i % 3]
        team = [
            {
                "tag": TAG,
                "name": "Nova",
                "brawler": {"id": [16000007, 16000013, 16000005][i % 3], "name": hero},
            },
            {"tag": "#AUTRE", "name": "Orion"},
            {"tag": "#RETIRE", "name": "Invisible"},
        ]
        battle = {
            "type": "soloRanked" if i % 2 else "ranked",
            "mode": "brawlBall",
            "result": ["victory", "defeat", "victory", "draw", "defeat"][i % 5],
            "teams": [team, []],
        }
        if request.node.name == "test_end_to_end" and i in (0, 2, 4):
            battle.update(mode="trioShowdown", rank={0: 3, 2: 4, 4: 0}[i])
        if i % 2 == 0:
            battle["trophyChange"] = [8, -6, 8, 0, -6][i % 5]
        event_mode = "showdown" if battle["mode"] == "trioShowdown" else "brawlBall"
        return {
            "battleTime": when.strftime("%Y%m%dT%H%M%S.000Z"),
            "battle": battle,
            "event": {"id": 15000015, "mode": event_mode, "map": "Stade"},
        }

    count = getattr(request, "param", 3200 if request.node.name == "test_end_to_end" else 48)
    save_battles(archive_path, TAG, [match(i) for i in range(count)])
    save_battles(archive_path, "#AUTRE", [match(1)])
    with closing(sqlite3.connect(archive_path)) as db, db:
        for sql in SCHEMA:
            db.execute(sql)
        db.execute(CREATE_PRESTIGE_POINTS)
        db.execute("CREATE TABLE club_snapshots(tag,observed,payload)")
        members = [
            {"tag": t, "name": n, "trophies": v}
            for t, n, v in [
                (TAG, "Nova", 45600),
                ("#AUTRE", "Orion", 38700),
                ("#RETIRE", "Invisible", 30000),
            ]
        ]
        for i in range(134):
            at = (now - timedelta(days=133 - i)).isoformat(timespec="microseconds")
            db.execute(
                "INSERT INTO account_trophy_points(player_tag,recorded_at,trophies) VALUES(?,?,?)",
                (TAG, at, 45600 - (133 - i) * 21 + (i % 7) * 12),
            )
            db.execute(
                "INSERT INTO account_prestige_trophy_points_v2 VALUES(?,?,?)",
                (TAG, at, 900 + i * 3),
            )
            for brawler_id, name, trophies in ROSTER:
                db.execute(
                    "INSERT INTO brawler_trophy_points VALUES(NULL,?,?,?,?,?,?)",
                    (TAG, brawler_id, name, at, trophies - 133 + i, 1),
                )
            club = {
                "tag": "#2CLUB",
                "name": "Éclipse",
                "members": members,
                "trophies": 114300,
                "requiredTrophies": 25000,
            }
            db.execute(
                "INSERT INTO club_snapshots VALUES(?,?,?)",
                ("#2CLUB", at, json.dumps(club)),
            )
    for i in range(31):
        save_ranked_profile(
            archive_path,
            TAG,
            {
                "rankedElo": 4800 + i * 15,
                "rankedRankName": "Diamant II",
                "rankedSeasonId": 1 if i < 10 else 2,
            },
            now - timedelta(days=30 - i),
        )
    client = TestClient(main.app)
    client.headers.update({"Authorization": "Bearer " + key, "X-BSTracker-Internal": "discord-v1"})
    yield client
    client.close()


def test_secret_file(api, monkeypatch, tmp_path):
    path = tmp_path / "key"
    monkeypatch.setenv("BSTRACKER_API_TOKEN_FILE", str(path))
    url = BASE + "health"
    for value in (
        None,
        "short",
        os.environ["BSTRACKER_API_TOKEN"],
        secrets.token_urlsafe(36),
    ):
        if value is not None:
            path.write_text(value, encoding="ascii")
        response = api.get(url)
        assert not response.content
        if not value or len(value) < 32:
            assert response.status_code == 404
        elif value == os.environ["BSTRACKER_API_TOKEN"]:
            assert response.status_code == 204
        else:
            assert response.status_code == 401
    api.headers["Authorization"] = "Bearer " + value
    assert api.get(url).status_code == 204


def test_auth(api, monkeypatch):
    url = BASE + "profil?tag=2ABC123"
    assert api.get(url, headers={"X-BSTracker-Internal": "no"}).status_code == 404
    response = api.get(url, headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401 and not response.content
    assert api.get(url + "&tag=AUTRE").status_code == 400
    assert api.get(url + "&email=x").status_code == 400
    replacement = secrets.token_urlsafe(36)
    monkeypatch.setenv("BSTRACKER_API_TOKEN", replacement)
    assert api.get(url).status_code == 401
    api.headers["Authorization"] = "Bearer " + replacement
    assert api.get(url).status_code == 200
    monkeypatch.delenv("BSTRACKER_API_TOKEN")
    assert api.get(url).status_code == 404


@pytest.mark.skipif(os.getenv("BSTRACKER_BENCH") != "1", reason="Mesure volontaire")
@pytest.mark.parametrize("api", [1000, 10000, 15000, 50000], indirect=True)
def test_archive_load(api, archive_path, request):
    import psutil

    process = psutil.Process()
    n = request.node.callspec.params["api"]
    url = BASE + "profil-complet?tag=2ABC123"
    with closing(sqlite3.connect(archive_path)) as db:
        db.execute("CREATE TABLE simulated_write(i INTEGER)")

    def probe():
        start = time.perf_counter()
        response = api.get("/robots.txt")
        mid = time.perf_counter()
        with closing(sqlite3.connect(archive_path)) as db, db:
            db.execute("INSERT INTO simulated_write VALUES (1)")
        return (
            response.status_code,
            round(1000 * (mid - start), 1),
            round(1000 * (time.perf_counter() - mid), 1),
        )

    probe()
    baseline = probe()
    for concurrency in (1, 2):
        rss = peak = process.memory_info().rss
        start, cpu = time.perf_counter(), time.process_time()
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = [pool.submit(api.get, url) for _ in range(concurrency)]
            busy = pool.submit(probe)
            while not all(job.done() for job in jobs):
                peak = max(peak, process.memory_info().rss)
                time.sleep(0.005)
            elapsed = time.perf_counter() - start
            results = [job.result().status_code for job in jobs]
            print(
                n,
                concurrency,
                results,
                "ms/cpu",
                round(elapsed * 1000),
                round(1000 * (time.process_time() - cpu)),
                "MiB",
                round(rss / 2**20),
                round(peak / 2**20),
                "base/load",
                baseline,
                busy.result(),
            )
            assert all(code in {200, 503} for code in results)
            if n > 15000:
                assert set(results) == {503}
    main.app.state.collector = Collector(archive_path)
    print(
        "cold",
        n,
        [api.get(BASE + path + "?tag=2ABC123").status_code for path in ("profil", "stats", "profil-complet")],
    )


@pytest.mark.skipif(os.getenv("BSTRACKER_BENCH") != "1", reason="Mesure volontaire")
@pytest.mark.parametrize("api", [10000], indirect=True)
def test_combined_load(api, client_factory, archive_path):
    from test_account_pages import MATHIS, _enter, _reply, _set_primary
    from test_play_sessions import battle

    web, calls = client_factory(_reply)
    _enter(web, "Orion")
    _set_primary(web, MATHIS)
    initial = save_battles(archive_path, "#MATHIS", [battle(i) for i in range(1000)])
    before = len(calls)
    url = BASE + "profil-complet?tag=2ABC123"
    snapshot = api.get(url)
    assert snapshot.status_code == 200
    python = ROOT / "discord_bot" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    with subprocess.Popen(
        [str(python), "-B", "bench_png.py", "--snapshot"],
        cwd=ROOT / "discord_bot",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as bot:
        try:
            bot.stdin.write(snapshot.content + b"\n")
            bot.stdin.flush()
            assert bot.stdout.readline().strip() == b"ready"

            def visit(client, route):
                start = time.perf_counter()
                response = client.get(route, follow_redirects=False)
                assert response.status_code == 200, (route, response.status_code)
                return round(1000 * (time.perf_counter() - start))

            with ThreadPoolExecutor(max_workers=3) as pool:
                jobs = [
                    pool.submit(visit, client, route)
                    for client, route in (
                        (web, "/sessions-jeu?days=0"),
                        (web, "/"),
                        (api, url),
                    )
                ]
                bot.stdin.write(b"go\n")
                bot.stdin.flush()
                time.sleep(0.025)
                start = time.perf_counter()
                assert save_battles(archive_path, "#MATHIS", [battle(1001)]) == initial + 1
                write = round(1000 * (time.perf_counter() - start))
                print(
                    "mixed ms analytics/home/api",
                    [job.result() for job in jobs],
                    "write",
                    write,
                )
            stdout, _ = bot.communicate(timeout=20)
            assert bot.returncode == 0 and b"[5, 5]" in stdout
            print(stdout.decode())
        finally:
            if bot.poll() is None:
                bot.kill()
    assert len(calls) == before


def test_privacy(api, monkeypatch, archive_path):
    before = archive_path.read_bytes()
    for path in [
        "profil?tag=RETIRE",
        "comparer?tag=AUTRE&tag2=RETIRE",
        "profil-complet?tag=INCONNU",
    ]:
        assert api.get(BASE + path).status_code == 404
    for path in [
        "club?tag=2CLUB",
        "classement?tag=2CLUB",
        "profil-complet?tag=2ABC123",
    ]:
        response = api.get(BASE + path)
        assert response.status_code == 200, path
        assert "no-store" in response.headers["cache-control"]
        assert not any(word in response.text for word in ("RETIRE", "Invisible", "hidden", "email", "114300"))
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "2ABC123")
    assert api.get(BASE + "profil?tag=2ABC123").status_code == 404
    assert archive_path.read_bytes() == before


def test_pagination_and_period(api):
    assert api.get(BASE + "historique?tag=2ABC123&page=0&limit=5").status_code == 400
    assert api.get(BASE + "historique?tag=2ABC123&page=1&limit=99").status_code == 400
    assert api.get(BASE + "progression?tag=2ABC123&period=365").status_code == 400
    assert api.get(BASE + "historique?tag=NEUF&page=1&limit=5").json()["total"] == 0
    assert api.get(BASE + "historique?tag=AUTRE&page=1&limit=5").json()["total"] == 1
    assert api.get(BASE + "profil?tag=NEUF").json()["trophies"] is None
    curve = api.get(BASE + "progression?tag=2ABC123&period=all").json()["trend"]
    assert len(curve["trophies"]) == 134
    assert sum(bool(p.get("break_before")) for p in curve["elo"]) == 1


def test_showdown_discord(api, archive_path):
    from app.discord_data import result

    start, stop = weekly.bounds(weekly.monday(datetime.now(UTC)) - weekly.WEEK)
    items = []
    for mode, last in (("soloShowdown", 10), ("duoShowdown", 5), ("trioShowdown", 4)):
        for place in [*range(1, last + 1), None, last + 1]:
            battle = {
                "type": "ranked",
                "trophyChange": 8,
                "result": "victory",
                "players": [{"tag": "#SURV", "brawler": {"id": 16000007, "name": "Jessie"}}],
            }
            if place is not None:
                battle["rank"] = place
            event = {"id": 15000001, "map": "Arena", "mode": "showdown"}
            if mode == "duoShowdown":
                event["mode"] = mode
            else:
                battle["mode"] = mode
            items.append(
                {
                    "battleTime": (start + timedelta(minutes=len(items) + 1)).isoformat(),
                    "battle": battle,
                    "event": event,
                }
            )
    save_battles(archive_path, "#SURV", items)
    with closing(sqlite3.connect(archive_path)) as db:
        week = weekly.player_week(db, weekly.tables(db), "#SURV", "trophees", start, stop, 5)
    expected = result(week["totals"])
    assert expected == {"wins": 8, "losses": 8, "draws": 3, "unknown": 6}
    for command in ("profil-complet", "recap", "progression", "stats"):
        suffix = "&period=all" if command == "progression" else ""
        response = api.get(BASE + command + "?tag=SURV" + suffix)
        assert response.status_code == 200, command
        data = response.json()
        assert data["results"] == expected
        if command == "profil-complet":
            for key in ("fighters", "maps", "modes"):
                assert data["top"][key][0]["results"] == expected
            assert [r["outcome"] for r in data["recent"]] == [
                "unknown",
                "unknown",
                "defeat",
                "draw",
                "victory",
            ]
            assert data["recent"][0]["placement"] is None
            history = api.get(BASE + "historique?tag=SURV&page=1&limit=5").json()
            assert data["recent"] == history["battles"]
    assert api.get(BASE + "brawlers?tag=SURV").json()["fighters"][0]["results"] == expected


def test_web_parity(api, archive_path):
    from app.discord_data import result
    from app.ranked_stats import RankedFilters, read_ranked_report

    ranked = api.get(BASE + "ranked?tag=2ABC123").json()
    assert ranked["results"] == result(read_ranked_report(archive_path, TAG, RankedFilters()).totals)
    assert ranked["elo_delta"] == 105
    assert api.get(BASE + "brawlers?tag=2ABC123").json()["fighters"][0]["delta"] == 133
    recap = api.get(BASE + "recap?tag=2ABC123").json()
    start, stop = weekly.bounds(weekly.monday(datetime.now(UTC)) - weekly.WEEK)
    with closing(sqlite3.connect(archive_path)) as db:
        week = weekly.player_week(db, weekly.tables(db), TAG, "trophees", start, stop, 5)
    assert recap["trophy_delta"] == week["curve"]["delta"]


def test_concurrency_and_quota(api):
    def call(_):
        return api.get(BASE + "profil-complet?tag=2ABC123").status_code

    with ThreadPoolExecutor(5) as pool:
        codes = list(pool.map(call, range(8)))
    assert 200 in codes and set(codes) <= {200, 429}
    discord_api.requests.extend([time.monotonic()] * 120)
    assert call(0) == 429


def test_disabled_and_caddy_boundary(api, monkeypatch):
    proxy = (ROOT / "Caddyfile").read_text(encoding="utf-8")
    assert proxy.count("respond /internal/* 404") == 2
    assert "header_up -X-BSTracker-Internal" in proxy
    monkeypatch.setenv("BSTRACKER_API_TOKEN", "short")
    assert api.get(BASE + "profil?tag=2ABC123").status_code == 404


def test_backend_failure(api, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(discord_api, "read", broken)
    response = api.get(BASE + "profil?tag=2ABC123")
    assert response.status_code == 503 and not response.content
    assert "internal detail" not in caplog.text
    assert os.environ["BSTRACKER_API_TOKEN"] not in caplog.text


def test_no_retired_member_in_aggregate(api, monkeypatch):
    data = api.get(BASE + "club?tag=2CLUB").json()
    assert data["members"] == 2 and data["trophies"] is None and data["delta_7d"] is None
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "")
    data = api.get(BASE + "club?tag=2CLUB").json()
    assert data["members"] == 3 and data["trophies"] == 114300 and data["delta_7d"] == 0


def test_end_to_end(api, tmp_path, monkeypatch, archive_path):
    monkeypatch.setenv("DISCORD_INTEGRATION_KEY", os.environ["BSTRACKER_API_TOKEN"])
    python = ROOT / "discord_bot" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        pytest.skip("Environnement Discord séparé requis")
    # Ne pas changer le niveau global de uvicorn.error pour les tests suivants.
    monkeypatch.setattr(logging.getLogger("uvicorn.access"), "disabled", True)
    config = uvicorn.Config(main.app, lifespan="off", log_config=None)
    server = uvicorn.Server(config)
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.025)
            assert server.started
            folder = Path(os.getenv("DISCORD_DEMO_PATH", tmp_path))
            subprocess.run(
                [str(python), "-B", "-m", "integration", str(port), str(folder)],
                cwd=ROOT / "discord_bot",
                check=True,
                timeout=100,
            )
            assert len(list(folder.glob("*.png"))) == 14
            if destination := os.getenv("DISCORD_FIXTURE_EXPORT"):
                with Path(destination).open("xb") as output:
                    output.write(archive_path.read_bytes())
        finally:
            server.should_exit = True
            worker.join(5)
