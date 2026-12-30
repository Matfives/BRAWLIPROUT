"""Mesure accélérée, une transaction par bascule, puis échantillon de répétitions."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from app.rotation_history import connect, observe


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


for hours in (24, 2):
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"rotations.sqlite3"
        with closing(connect(path)) as db:
            total = 0
            duration = hours * 3600
            for i in range(1095*24//hours):
                t = 1800000000 + i*duration
                rows = [dict(slotId=j, startTime=stamp(t), endTime=stamp(t+duration),
                             event=dict(mode="fixture", modeId=42, id=i%7+1, map="Test")) for j in range(14)]
                start = perf_counter()
                observe(db, rows, t, source="fixture")
                total += perf_counter()-start
                days = (i+1)*hours/24
                if days in (30,365,1095):
                    start = perf_counter()
                    for k in range(1,51):
                        observe(db, rows, t+k, source="fixture")
                    repeat = (perf_counter()-start)/50
                    db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                    print(hours, int(days), (i+1)*14, path.stat().st_size, round(total,3), round(repeat*1000,3),
                          round(total+(days*96-i-1)*repeat,2), flush=True)
