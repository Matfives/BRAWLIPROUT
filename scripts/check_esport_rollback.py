"""Exercice hors ligne. Une base temporaire distincte par paire d’images."""
import sys
from contextlib import closing
from importlib.util import find_spec
from pathlib import Path

from app import accounts, sqlite_backup
from app.account_pages import AccountSession
from app.battle_archive import save_battles

PASSWORD = "Mot-de-passe-de-test"


def session(path):
    token = accounts.authenticate(path, "Owner", PASSWORD)
    assert token
    return AccountSession(accounts.read_account(path, token), token)


def build_team(path, owner):
    from app.esport import change
    slug = change(path, owner, None, dict(action="create", name="Fictive")).split("/")[-1]
    change(path, owner, slug, dict(action="create_roster", name="Académie"))
    change(path, owner, slug, dict(action="add", roster="1", role="starter", tag="TEST"))


def seed(path):
    if path.exists():
        raise FileExistsError(path)
    accounts.create_account(path, "Owner", PASSWORD)
    save_battles(path, "TEST", [])
    if find_spec("app.esport"):
        build_team(path, session(path))
    sqlite_backup.verify_database(path, quarantine=True)


def migrate(path):
    from app.esport import change
    owner = session(path)
    with closing(sqlite_backup.open_read_only(path)) as db:
        exists = sqlite_backup.verify_esport(db)
        assert not sqlite_backup.verify_coach(db)
    if not exists:
        build_team(path, owner)
    with closing(sqlite_backup.open_read_only(path)) as db:
        slug = db.execute("SELECT slug FROM esport_organizations").fetchone()[0]
    change(path, owner, slug, dict(action="role", roster="1", member="1", role="captain"))
    sqlite_backup.verify_database(path, quarantine=True)


def previous(path):
    sqlite_backup.verify_database(path)
    try:
        sqlite_backup.verify_database(path, quarantine=True)
    except sqlite_backup.InvalidBackup:
        pass
    else:
        raise AssertionError("L’ancien outil de quarantaine devrait refuser les tables Coach.")
    owner = session(path)
    assert accounts.set_favorite(path, owner.token, "#TEST", name="Fictif")
    save_battles(path, "TEST", [{"battleTime": "20261205T142530.000Z"}])
    if find_spec("app.esport"):
        from app.esport import change
        with closing(sqlite_backup.open_read_only(path)) as db:
            slug = db.execute("SELECT slug FROM esport_organizations").fetchone()[0]
        change(path, owner, slug, dict(action="role", roster="1", member="1", role="substitute"))


def current(path):
    from app.esport import change
    from app.esport_analytics import report
    from app.esport_history import role_changes
    owner = session(path)
    sqlite_backup.verify_database(path, quarantine=True)
    with closing(sqlite_backup.open_read_only(path)) as db:
        slug, user = db.execute("SELECT slug,owner_id FROM esport_organizations").fetchone()
        assert user == owner.account.id
        assert db.execute("SELECT player_tag FROM esport_members").fetchall() == [("#TEST",)]
        assert db.execute("SELECT player_tag FROM brawliprout_favorites").fetchall() == [("#TEST",)]
        assert db.execute("SELECT COUNT(*) FROM battles").fetchone()[0] == 1
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        roles = [role for _, role in role_changes(db, 1)]
        assert roles in (["captain", "starter"], [None, "captain", None])
    assert report(path, owner, slug, 1)["unique"] == 0
    change(path, owner, slug, dict(action="role", roster="1", member="1", role="starter"))
    sqlite_backup.verify_database(path, quarantine=True)


if __name__ == "__main__":
    stage, folder = sys.argv[1:]
    fixture = Path(folder) / "esport-rollback-fixture.sqlite3"
    {"seed": seed, "migrate": migrate, "previous": previous, "current": current}[stage](fixture)
    print("OK", stage)
