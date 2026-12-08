"""Copie cohérente vers un nouveau fichier SQLite, pour sauvegarder ou restaurer."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def backup_database(source: Path, destination: Path) -> None:
    if destination.exists():
        raise FileExistsError(destination)

    source_uri = source.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(source_uri, uri=True)) as live_db:
        with TemporaryDirectory(dir=destination.parent) as temp_dir:
            snapshot = Path(temp_dir) / "snapshot.sqlite3"
            snapshot.touch(mode=0o600)
            with closing(sqlite3.connect(snapshot)) as backup:
                live_db.backup(backup, pages=256)
                backup.execute("PRAGMA journal_mode = DELETE")

            # Publie le fichier complet sans écraser une sauvegarde créée entre-temps.
            destination.hardlink_to(snapshot)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        backup_database(args.source, args.destination)
    except FileExistsError:
        parser.exit(1, f"Le fichier de destination {args.destination} existe déjà.\n")
    except (OSError, sqlite3.Error) as error:
        parser.exit(1, f"Impossible de copier la base SQLite ({error}).\n")


if __name__ == "__main__":
    main()
