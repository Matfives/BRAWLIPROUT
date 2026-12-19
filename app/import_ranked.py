"""Importer une fois le fichier Classé des versions de test, collecte arrêtée."""

import argparse
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.config import normalize_tag
from app.ranked_history import RANKED_SCHEMA
from app.sqlite_backup import InvalidBackup, open_read_only, verify_quarantine_schema, verify_ranked_schema


def _utc_stamp(value: object) -> bool:
    if not isinstance(value, str):
        return False
    parsed = datetime.fromisoformat(value)
    return parsed.tzinfo == timezone.utc and value == parsed.isoformat(timespec="microseconds")


def import_ranked(archive: Path) -> int:
    source = archive.with_name(archive.name + ".ranked.sqlite3")
    if not archive.is_file() or not source.is_file() or source.is_symlink() or source.samefile(archive):
        raise ValueError("Base principale ou fichier Classé distinct introuvable.")
    inserted = 0
    with closing(open_read_only(source)) as old, closing(
        sqlite3.connect(archive.resolve().as_uri() + "?mode=rw", uri=True)
    ) as db, db:
        old.execute("PRAGMA trusted_schema = OFF")
        old.execute("BEGIN")
        verify_quarantine_schema(old)
        if old.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise InvalidBackup("Fichier Classé endommagé.")
        rows = old.execute("""
            SELECT player_tag, recorded_at, last_seen, rank_name, elo, season
            FROM ranked_profile_points ORDER BY player_tag, recorded_at
        """)
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("BEGIN IMMEDIATE")
        db.execute(RANKED_SCHEMA)
        verify_ranked_schema(db)
        for tag, stamp, seen, rank, elo, season in rows:
            if (not isinstance(tag, str) or normalize_tag(tag) != tag or not isinstance(rank, str)
                    or not _utc_stamp(stamp) or not _utc_stamp(seen) or seen < stamp
                    or any(v is not None and (type(v) is not int or v < 0) for v in (elo, season))):
                raise ValueError("Relevé Classé invalide.")
            current = db.execute("""
                SELECT last_seen, rank_name, elo, season FROM ranked_profile_points
                WHERE player_tag = ? AND recorded_at = ?
            """, (tag, stamp)).fetchone()
            if current is None:
                db.execute("INSERT INTO ranked_profile_points VALUES (?, ?, ?, ?, ?, ?)",
                           (tag, stamp, seen, rank, elo, season))
                inserted += 1
            elif current[1:] != (rank, elo, season):
                raise ValueError("Relevés contradictoires pour un même joueur au même instant.")
            elif seen > current[0]:
                db.execute("UPDATE ranked_profile_points SET last_seen = ? WHERE player_tag = ? AND recorded_at = ?",
                           (seen, tag, stamp))
    return inserted


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Base SQLite principale existante")
    try:
        count = import_ranked(parser.parse_args().archive)
    except (InvalidBackup, ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"Import annulé ({error}).\n")
    print(f"Nouveaux relevés importés : {count}")
