import sqlite3
from contextlib import closing

import pytest

from app import accounts, config
from app.battle_archive import read_archive, save_battles
from app.sqlite_backup import backup_database


def test_default_database_path_preserves_the_local_history():
    assert config.load_database_path() == config.ROOT_DIR / "battles.sqlite3"


def test_database_path_uses_dotenv_and_resolves_relative_paths_from_the_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config.ENV_FILE.write_text('BRAWL_DB_PATH="data/espace de test.sqlite3"\n', encoding="utf-8")
    assert config.load_database_path() == config.ROOT_DIR / "data" / "espace de test.sqlite3"

    custom_path = tmp_path / "base distincte.sqlite3"
    monkeypatch.setenv("BRAWL_DB_PATH", str(custom_path))
    assert config.load_database_path() == custom_path


def test_online_backup_and_restore_preserve_accounts_favorites_and_battles(archive_path, tmp_path, battlelog):
    # Garde le WAL ouvert pour que la copie doive aussi inclure ses données validées.
    with closing(sqlite3.connect(archive_path)) as writer:
        assert writer.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
        writer.execute("BEGIN")
        writer.execute("SELECT name FROM sqlite_schema").fetchall()
        password = "phrase-secrète-pour-tests"
        token = accounts.create_account(archive_path, "Mathis", password)
        account_id = accounts.read_account(archive_path, token).id
        assert accounts.set_favorite(archive_path, token, "#8JADE", name="Jade")
        battle = battlelog["items"][0]
        assert save_battles(archive_path, "#8JADE", [battle]) == 1
        assert archive_path.with_suffix(".sqlite3-wal").stat().st_size > 0

        writer.rollback()
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE brawliprout_favorites SET player_name = 'Non validé'")
        snapshot = tmp_path / "copie.sqlite3"
        backup_database(archive_path, snapshot)
        writer.rollback()

    restored = tmp_path / "restauration.sqlite3"
    backup_database(snapshot, restored)
    with closing(sqlite3.connect(restored)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    session = accounts.authenticate(restored, "Mathis", password)
    assert accounts.read_account(restored, session).id == account_id
    assert accounts.read_favorites(restored, account_id) == [accounts.FavoritePlayer("#8JADE", "Jade")]
    assert read_archive(restored, "#8JADE") == (1, [battle])


def test_backup_refuses_to_replace_an_existing_database(archive_path, tmp_path):
    save_battles(archive_path, "#8JADE", [])
    existing = tmp_path / "copie.sqlite3"
    existing.write_bytes(b"donnees existantes")
    with pytest.raises(FileExistsError):
        backup_database(archive_path, existing)
    assert existing.read_bytes() == b"donnees existantes"


def test_backup_cannot_create_a_missing_source(archive_path, tmp_path):
    snapshot = tmp_path / "copie.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        backup_database(archive_path, snapshot)
    assert not archive_path.exists()
    assert not snapshot.exists()
