"""Diagnostic local agrégé. Exécuter avec python -m scripts.ranked_v3_coverage CHEMIN."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from app.config import withdrawn
from app.ranked_v3.archive import Timeline, _rounds
from app.ranked_v3.series import reconstruct


def coverage(path):
    counts = Counter(rounds=0, covered=0, bo1=0, bo3=0, unresolved=0)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        profiles = db.execute("SELECT 1 FROM sqlite_master WHERE name='ranked_profile_points'").fetchone()
        for (tag,) in db.execute("SELECT DISTINCT player_tag FROM battles"):
            if withdrawn(tag):
                continue
            timeline = Timeline(db.execute("""
                SELECT recorded_at,last_seen,rank_name,elo,season
                FROM ranked_profile_points WHERE player_tag=? ORDER BY recorded_at
            """, (tag,)) if profiles else [])
            for group in reconstruct(_rounds(db, tag, timeline, {})):
                counts["rounds"] += len(group.rounds)
                if group.kind:
                    counts["covered"] += len(group.rounds)
                    counts[group.kind.lower()] += 1
                else:
                    counts["unresolved"] += 1
    total = counts["rounds"]
    return dict(counts, coverage_percent=round(100*counts["covered"]/total, 2) if total else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(coverage(args.archive)))
    except (sqlite3.Error, OSError, ValueError, TypeError, OverflowError):
        parser.exit(1, "Diagnostic impossible. Vérifier la copie SQLite et sa configuration.\n")
