"""Métriques bornées du processus, sans contenu de requête ni identifiant personnel."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from time import time


@dataclass
class Cycle:
    started_at: datetime
    ended_at: datetime | None = None
    seconds: float | None = None
    planned: int | None = None
    processed: int = 0
    successful: int = 0
    failed: int = 0
    inserted: int = 0
    duplicates: int = 0
    coverage_warnings: int = 0
    error: str | None = None


class CollectionMetrics:
    def __init__(self):
        self.started_at = datetime.now(timezone.utc)
        self.interval: float | None = None
        self.running = False
        self.active: Cycle | None = None
        self.last: Cycle | None = None
        self.next_at: datetime | None = None
        self.cycle_count = 0
        self.total_seconds = 0.0
        self.last_error: str | None = None
        self._hours: dict[int, Counter] = {}

    def record_api(self, origin: str, endpoint: str, status: int | None, seconds: float) -> None:
        hour = int(time() // 3600)
        if hour not in self._hours:
            for expired in [key for key in self._hours if not hour - 720 < key <= hour]:
                del self._hours[expired]
        bucket = self._hours.setdefault(hour, Counter())
        key = (origin, endpoint)
        outcome = (
            "network" if status is None else "ok" if status == 200 else "limited" if status == 429
            else "forbidden" if status == 403 else "server" if 500 <= status < 600 else "other"
        )
        bucket[(*key, outcome)] += 1
        bucket[(*key, "seconds")] += seconds

    def api_summary(self, hours: int) -> list[dict]:
        until = int(time() // 3600)
        counts = Counter()
        for hour, bucket in self._hours.items():
            if until - hours < hour <= until:
                counts.update(bucket)
        rows = []
        for origin, endpoint in sorted({key[:2] for key in counts}):
            row = {kind: counts[origin, endpoint, kind] for kind in
                   ("ok", "limited", "forbidden", "server", "network", "other")}
            total = sum(row.values())
            rows.append(dict(row, origin=origin, endpoint=endpoint, total=total,
                             failed=total - row["ok"], mean_ms=1000 * counts[origin, endpoint, "seconds"] / total))
        return rows
