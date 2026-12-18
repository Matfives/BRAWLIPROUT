import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from app import accounts
from app.battle_archive import read_archive, save_battles

PASSWORD = "phrase-secrète-pour-tests"


def test_argon2id_stores_only_password_and_session_hashes(archive_path):
    session = accounts.create_account(archive_path, " Mathis ", PASSWORD)
    with closing(sqlite3.connect(archive_path)) as connection:
        password_hash, = connection.execute("SELECT password_hash FROM brawliprout_accounts").fetchone()
        token_hash, = connection.execute("SELECT token_hash FROM brawliprout_sessions").fetchone()
    assert password_hash.startswith("$argon2id$") and accounts.PASSWORDS.verify(password_hash, PASSWORD)
    assert len(token_hash) == 64 and session != token_hash
    with pytest.raises(accounts.AccountError, match="déjà utilisé"):
        accounts.create_account(archive_path, "MATHIS", PASSWORD)
    assert accounts.authenticate(archive_path, "mathis", "un mauvais mot de passe") is None
    assert accounts.authenticate(archive_path, "inconnu", PASSWORD) is None
    assert accounts.read_account(archive_path, session).username == "Mathis"


def test_session_expiry_and_logout_can_only_end_the_current_session(archive_path, monkeypatch):
    now = 1234567
    monkeypatch.setattr(accounts, "time", lambda: now)
    first = accounts.create_account(archive_path, "Mathis", PASSWORD)
    other = accounts.authenticate(archive_path, "Mathis", PASSWORD)
    assert first != other
    assert accounts.read_account(archive_path, other).username == "Mathis"
    accounts.end_session(archive_path, first)
    assert accounts.read_account(archive_path, first) is None
    assert not accounts.save_primary_profile(archive_path, first, "8jade", "Jade")
    now += accounts.SESSION_SECONDS
    assert accounts.read_account(archive_path, other) is None
    assert not accounts.save_primary_profile(archive_path, other, "8jade", "Jade")


def test_preferences_for_one_tag_are_independent_and_preserve_existing_battles(archive_path):
    battle = {"battleTime": "20261204T150000.000Z", "battle": {"type": "ranked", "trophyChange": 0}}
    save_battles(archive_path, "#8JADE", [battle])

    first = accounts.create_account(archive_path, "Mathis", PASSWORD)
    second = accounts.create_account(archive_path, "Camille", PASSWORD)
    assert accounts.save_primary_profile(archive_path, first, " 8jade ", "Jade")
    assert accounts.save_primary_profile(archive_path, second, "#8JADE", "Jade")
    assert accounts.read_account(archive_path, first).primary_tag == accounts.read_account(archive_path, second).primary_tag == "#8JADE"
    assert not accounts.save_primary_profile(archive_path, second, "9sacha", "Sacha")
    assert accounts.save_primary_profile(archive_path, second, "9sacha", "Sacha", expected_tag="#8JADE")
    assert not accounts.save_primary_profile(archive_path, second, "8jade", "Jade", expected_tag="#8JADE")
    accounts.end_session(archive_path, first)

    reconnexion = accounts.authenticate(archive_path, "mathis", PASSWORD)
    assert accounts.read_account(archive_path, reconnexion) == accounts.Account(1, "Mathis", "#8JADE", "Jade")
    assert accounts.read_account(archive_path, second) == accounts.Account(2, "Camille", "#9SACHA", "Sacha")
    assert read_archive(archive_path, "#8JADE") == (1, [battle])


def test_login_rate_limit_is_atomic_and_expires_for_a_username(archive_path, monkeypatch):
    now = 1234567
    monkeypatch.setattr(accounts, "time", lambda: now)
    with ThreadPoolExecutor(max_workers=8) as pool:
        delays = list(pool.map(lambda index: accounts.reserve_attempt(
            archive_path, f"192.0.2.{index + 1}", username="Mathis" if index % 2 else "mathis",
        ), range(8)))

    assert sorted(delays) == [0] * 5 + [accounts.ATTEMPT_WINDOW_SECONDS] * 3
    now += accounts.ATTEMPT_WINDOW_SECONDS
    assert accounts.reserve_attempt(archive_path, "192.0.2.1", username="Mathis") == 0


def test_login_rate_limit_applies_across_usernames_from_one_ip(archive_path):
    ip = "192.0.2.1"
    for index in range(20):
        assert accounts.reserve_attempt(archive_path, ip, username=f"joueur{index}") == 0
    assert accounts.reserve_attempt(archive_path, ip, username="autre-joueur") > 0
    assert accounts.reserve_attempt(archive_path, "192.0.2.2", username="autre-joueur") == 0


def test_parallel_favorite_actions_are_idempotent_for_the_normalized_tag(archive_path):
    token = accounts.create_account(archive_path, "Mathis", PASSWORD)
    account_id = accounts.read_account(archive_path, token).id
    tags = ("#8JADE", " 8jade ")
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(pool.map(lambda tag: accounts.set_favorite(archive_path, token, tag, name="Jade"), tags))
        assert accounts.read_favorites(archive_path, account_id) == [accounts.FavoritePlayer("#8JADE", "Jade")]
        assert all(pool.map(lambda tag: accounts.set_favorite(archive_path, token, tag, name=None), tags))
    assert accounts.read_favorites(archive_path, account_id) == []
    accounts.end_session(archive_path, token)
    assert not accounts.set_favorite(archive_path, token, "#8JADE", name="Jade")
