"""Mesure reproductible du service Coach Center avec des journaux synthétiques."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter

from app import accounts, esport
from app.account_pages import AccountSession
from app.battle_archive import save_battles
from app.esport_analytics import MAX_ROWS, report


def sample(i, start):
    teams = [[{"tag": f"#{prefix}{player}", "brawler": {"id": 16000000+player}}
              for player in range(3)] for prefix in ("A", "B")]
    return {"battleTime": (start - timedelta(minutes=i)).isoformat(),
            "event": {"mode": "gemGrab", "map": "Mine", "id": 15000001},
            "battle": {"mode": "gemGrab", "type": "ranked", "teams": teams,
                       "result": "victory" if i % 3 else "defeat"}}


def bench():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "bench.sqlite3"
        token = accounts.create_account(path, "Coach", "Mot-de-passe-de-test")
        session = AccountSession(accounts.read_account(path, token), token)
        slug = esport.change(path, session, None, dict(action="create", name="Fictive")).split("/")[-1]
        esport.change(path, session, slug, dict(action="create_roster", name="A"))
        tags = ["#A0", "#A1", "#A2"]
        for tag in tags:
            esport.change(path, session, slug, dict(action="add", roster="1", role="starter", tag=tag))
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE esport_members SET joined_at=1")
        start = datetime.now(timezone.utc) - timedelta(minutes=1)
        previous = 0
        for size in (30, 500, 2000, 10000):
            for tag in tags:
                save_battles(path, tag, [sample(i, start) for i in range(previous, size)])
            previous = size

            def read(barrier=None):
                if barrier:
                    barrier.wait(timeout=10)
                begin = perf_counter()
                result = report(path, session, slug, 1, "all", filters=dict(
                    level="exact", player="", mode="", arena=0, focus="", games=1, members=1, places=1, comps=1))
                assert result["complete"] == result["unique"]
                assert result["unique"] == min(size, MAX_ROWS//3)
                assert result["partial"] == (size * 3 > MAX_ROWS)
                return (perf_counter()-begin)*1000

            single = [read() for _ in range(5)]
            concurrent = []
            with ThreadPoolExecutor(max_workers=2) as pool:
                for _ in range(3):
                    gate = Barrier(2)
                    concurrent.extend(pool.map(read, [gate, gate]))
            print(f"{size*3} rows, {min(size, MAX_ROWS//3)} matches, "
                  f"median single {median(single):.1f} ms, paired {median(concurrent):.1f} ms, "
                  f"max paired {max(concurrent):.1f} ms")


if __name__ == "__main__":
    bench()
