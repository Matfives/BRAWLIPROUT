"""Droits administrateur accordés explicitement à un compte existant, via le serveur."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from unicodedata import normalize

from app.config import load_database_path
from app.sqlite_backup import interrupt_stream

SCHEMA = """
CREATE TABLE IF NOT EXISTS brawliprout_admins (
    account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE
)
"""


def admin_granted(db: sqlite3.Connection, account_id: int) -> bool:
    return db.execute(
        'SELECT 1 FROM brawliprout_admins WHERE account_id = ?', (account_id,),
    ).fetchone() is not None


def is_admin(path: Path, account_id: int) -> bool:
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            return admin_granted(db, account_id)
    except sqlite3.Error:
        return False


def set_admin(path: Path, username: str, *, enabled: bool) -> int:
    # mode=rw interdit de créer accidentellement une base vide au mauvais endroit.
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True)) as db, db:
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('BEGIN IMMEDIATE')
        row = db.execute(
            'SELECT id FROM brawliprout_accounts WHERE username_key = ?',
            (normalize('NFKC', username).strip().casefold(),),
        ).fetchone()
        if row is None:
            raise ValueError('Compte introuvable : aucun droit accordé.')
        db.execute(SCHEMA)
        if enabled:
            db.execute('INSERT OR IGNORE INTO brawliprout_admins VALUES (?)', (row[0],))
        else:
            interrupt_stream(db, "revoked", row[0])
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='stream_overlays'").fetchone():
                db.execute("UPDATE stream_overlays SET token_hash=NULL WHERE account_id=?", (row[0],))
            db.execute('DELETE FROM brawliprout_admins WHERE account_id = ?', (row[0],))
        return row[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['grant', 'revoke'])
    parser.add_argument('username')
    args = parser.parse_args()
    try:
        account_id = set_admin(load_database_path(), args.username, enabled=args.action == 'grant')
    except (sqlite3.Error, ValueError) as error:
        parser.exit(1, f'Opération impossible : {error}\n')
    print(f'Compte #{account_id} : droits administrateur {"accordés" if args.action == "grant" else "retirés"}.')


if __name__ == '__main__':
    main()
