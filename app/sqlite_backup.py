"""Copie cohérente vers un nouveau fichier SQLite, pour sauvegarder ou restaurer."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


class InvalidBackup(ValueError):
    pass


# Les autres tables, dont celles des trophées, des objectifs et des skins,
# sont créées à la première utilisation de leurs fonctionnalités.
REQUIRED_COLUMNS = {
    "brawliprout_accounts": {"id", "username", "username_key", "password_hash", "primary_tag", "primary_name"},
    "brawliprout_sessions": {"token_hash", "account_id", "expires_at"},
    "brawliprout_favorites": {"account_id", "player_tag", "player_name"},
    "battles": {"player_tag", "battle_key", "battle_time", "payload"},
}


def open_read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def backup_database(source: Path, destination: Path) -> None:
    if destination.exists():
        raise FileExistsError(destination)

    with closing(open_read_only(source)) as live_db:
        with TemporaryDirectory(dir=destination.parent) as temp_dir:
            snapshot = Path(temp_dir) / "snapshot.sqlite3"
            snapshot.touch(mode=0o600)
            with closing(sqlite3.connect(snapshot)) as backup:
                live_db.backup(backup, pages=256)
                backup.execute("PRAGMA journal_mode = DELETE")

            # Publie le fichier complet sans écraser une sauvegarde créée entre-temps.
            destination.hardlink_to(snapshot)


def verify_database(path: Path) -> None:
    """Exige un instantané Brawliprout exploitable, sans renvoyer ses données."""
    try:
        with closing(open_read_only(path)) as db:
            db.execute("BEGIN")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise InvalidBackup("Le contrôle d’intégrité SQLite a échoué.")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise InvalidBackup("Des relations SQLite sont incohérentes.")
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
            if not REQUIRED_COLUMNS.keys() <= tables:
                raise InvalidBackup("Des tables Brawliprout sont manquantes.")
            for table, required in REQUIRED_COLUMNS.items():
                columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                if not required <= columns:
                    raise InvalidBackup("Le schéma attendu de Brawliprout est incomplet.")
            if not any(db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                       for table in ("brawliprout_accounts", "battles")):
                raise InvalidBackup("La base Brawliprout ne contient ni compte ni partie.")
    except sqlite3.Error:
        raise InvalidBackup("La base SQLite est absente ou illisible.") from None


def prepare_restored_database(path: Path, *, quarantine: bool = False) -> None:
    """Neutralise les accès issus de la sauvegarde sur une copie de travail."""
    verify_database(path)
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA secure_delete = ON")
            db.execute("BEGIN IMMEDIATE")
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
            for table in ("brawliprout_account_deletions", "brawliprout_account_email_changes",
                          "brawliprout_email_verifications", "brawliprout_sessions"):
                if table in tables:
                    db.execute(f"DELETE FROM {table}")
            if quarantine:
                columns = {row[1] for row in db.execute("PRAGMA table_info(brawliprout_accounts)")}
                assignments = ["password_hash = ?"]
                assignments.extend(f"{name} = NULL" for name in (
                    "email_verified_at", "email", "email_key", "primary_tag", "primary_name",
                ) if name in columns)
                db.execute(f"UPDATE brawliprout_accounts SET {', '.join(assignments)}", ("!restauration-bloquee",))
                if "brawliprout_admins" in tables:
                    db.execute("DELETE FROM brawliprout_admins")
    except sqlite3.Error:
        raise InvalidBackup("La neutralisation des accès restaurés a échoué.") from None
    verify_database(path)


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
