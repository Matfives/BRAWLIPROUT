"""Mesure locale du modèle de vue public, sans HTTP, rendu ni SQLite."""
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

from app.map_center import normalize, save_cache, view

with TemporaryDirectory() as tmp:
    path = Path(tmp) / "rotations.json"
    for count in (12, 128):
        rows = [dict(startTime=f"20261229T12{i // 60:02}{i % 60:02}.000Z",
                     endTime="20261230T010000.000Z",
                     event=dict(mode="gemGrab", map="Hard Rock Mine", id=15000007))
                for i in range(count)]
        save_cache(path, dict(rows=normalize(rows), updated=1798545600, retry=1798546500))
        assert len(view(path, 1798545600)["cards"]) == count
        durations = []
        for _ in range(300):
            start = perf_counter()
            view(path, 1798545600)
            durations.append((perf_counter() - start) * 1000)
        print(count, path.stat().st_size, round(median(durations), 3),
              round(quantiles(durations, n=100)[94], 3))
