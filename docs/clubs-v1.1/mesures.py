"""PYTHONPATH=. python docs/clubs-v1.1/mesures.py"""
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from app.club_history import rankings
from app.club_rankings import SCHEMA, ZONES

now = datetime.now(timezone.utc)
with TemporaryDirectory() as folder:
    path = Path(folder) / "bench.db"
    with closing(sqlite3.connect(path)) as db, db:
        for sql in SCHEMA.values():
            db.execute(sql)
        begin = perf_counter()
        for i in range(1440):
            stamp = int(now.timestamp()) - (1439 - i) * 1800
            for zone in ZONES:
                db.execute("INSERT INTO club_rank_runs VALUES(?,?, 'ok')", (zone, stamp))
                db.executemany("INSERT INTO club_rank_points VALUES(?,?,?,?,?)",
                    ((f"#ABC{j:06}", zone, stamp, j, 1900000-j) for j in range(1,201)))
        db.commit()
        print(path.stat().st_size, "bytes", perf_counter()-begin, "s")
    for tag in ("#ABC000001", "#OUT"):
        durations = []
        for _ in range(21):
            begin = perf_counter()
            rankings(path, tag, 7, now)
            durations.append((perf_counter()-begin)*1000)
        print(tag, "median / p95 ms", median(durations), sorted(durations)[19])
