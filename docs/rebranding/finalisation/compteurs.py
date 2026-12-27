"""Lecture seule sur SQLite ou sur la copie gzip issue de recover, jamais sur le lot age."""
import gzip
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

TABLES = (
    "brawliprout_accounts", "brawliprout_favorites", "battles",
    "account_trophy_points", "brawler_trophy_points", "account_prestige_trophy_points",
    "account_prestige_trophy_points_v2",
    "ranked_profile_points", "club_snapshots", "stream_overlays", "stream_sessions",
)


def counts(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        for name in TABLES:
            if name not in tables:
                if name in ("brawliprout_accounts", "battles", "stream_sessions"):
                    raise SystemExit("Table attendue absente : " + name)
                print(name, "absente")
                continue
            print(name, db.execute(f"SELECT count(*) FROM {name}").fetchone()[0])
        if "account_trophy_points" in tables:
            print("Dernier relevé", db.execute("SELECT max(recorded_at) FROM account_trophy_points").fetchone()[0])
        if "stream_overlays" in tables:
            print("Liens actifs", db.execute("SELECT count(token_hash) FROM stream_overlays").fetchone()[0])
        if db.execute("SELECT 1 FROM stream_sessions WHERE active=1 LIMIT 1").fetchone():
            raise SystemExit("Live actif, suspendre la bascule")


if __name__ == "__main__":
    source = Path(sys.argv[1])
    if source.name.endswith(".sqlite3.gz"):
        with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
            copy = Path(tmp) / "controle.sqlite3"
            with gzip.open(source, "rb") as archive, copy.open("xb") as target:
                shutil.copyfileobj(archive, target)
            counts(copy)
    elif source.suffix == ".sqlite3":
        counts(source)
    else:
        raise SystemExit("Fichier SQLite ou quarantaine .sqlite3.gz attendu")
