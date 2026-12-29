"""Exercice hors ligne sur un répertoire temporaire, avec les deux versions de l'application."""
import sys
from contextlib import closing
from pathlib import Path

from app import accounts, sqlite_backup
from app.battle_archive import save_battles


def seed(path):
    from app.account_pages import AccountSession
    from app.esport import change
    if path.exists():
        raise FileExistsError(path)
    token = accounts.create_account(path, "Owner", "Mot-de-passe-de-test")
    session = AccountSession(accounts.read_account(path, token), token)
    save_battles(path, "TEST", [])
    slug = change(path, session, None, dict(action="create", name="Fictive")).split("/")[-1]
    change(path, session, slug, dict(action="create_roster", name="Académie"))
    change(path, session, slug, dict(action="add", roster="1", role="starter", tag="TEST"))
    from app.esport_analytics import report
    assert report(path, session, slug, 1)["unique"] == 0
    sqlite_backup.verify_database(path, quarantine=True)


def previous(path):
    sqlite_backup.verify_database(path)
    # V1.1 connaît déjà les six tables et tous les index Esport.
    sqlite_backup.verify_database(path, quarantine=True)
    token = accounts.authenticate(path, "Owner", "Mot-de-passe-de-test")
    assert token and accounts.set_favorite(path, token, "#TEST", name="Fictif")
    save_battles(path, "TEST", [{"battleTime": "20261205T142530.000Z"}])


def current(path):
    sqlite_backup.verify_database(path, quarantine=True)
    with closing(sqlite_backup.open_read_only(path)) as db:
        assert db.execute("SELECT player_tag FROM esport_members").fetchall() == [("#TEST",)]
        assert db.execute("SELECT player_tag FROM brawliprout_favorites").fetchall() == [("#TEST",)]
        assert db.execute("SELECT COUNT(*) FROM battles").fetchone()[0] == 1
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


if __name__ == "__main__":
    stage, folder = sys.argv[1:]
    fixture = Path(folder) / "esport-rollback-fixture.sqlite3"
    {"seed": seed, "previous": previous, "current": current}[stage](fixture)
    print("OK", stage)
