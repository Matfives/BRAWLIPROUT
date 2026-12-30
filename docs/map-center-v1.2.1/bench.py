"""Mesures réelles sur un fichier temporaire. Aucun accès au cache ou à l'API."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from history import connect, observe
from cycles import predict


def fixture(slot, start, key, duration=900, mode="testMode"):
    def stamp(t):
        return datetime.fromtimestamp(t, timezone.utc).isoformat()
    return dict(slotId=slot, startTime=stamp(start), endTime=stamp(start + duration),
                event=dict(mode=mode, modeId=42, map=f"Fictive {key}", id=key))


def run(days=1095):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "lab.db"
        with closing(connect(path)) as db:
            wall, cpu = perf_counter(), process_time()
            for day in range(days):
                start = 1800000000 + day * 86400
                rows = [fixture(i, start, 100 + i * 7 + day % 7, 86400) for i in range(14)]
                for now in range(start, start + 86400, 900):
                    observe(db, rows, now, "lab")
                if day + 1 in (30, 365, 1095, days):
                    db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                    elapsed, used = perf_counter() - wall, process_time() - cpu
                    count = db.execute("SELECT COUNT(*) FROM occurrence").fetchone()[0]
                    before = perf_counter()
                    for _ in range(20):
                        for slot in range(14):
                            assert predict(db, "lab", slot, now).period == 7
                    print(day + 1, count, path.stat().st_size, round(elapsed, 3), round(used, 3),
                          round((perf_counter() - before) * 50, 3), flush=True)


if __name__ == "__main__":
    run()
