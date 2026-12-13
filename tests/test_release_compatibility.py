import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import accounts, email_verification, main
from app.account_deletion import AccountDeletion
from app.admin_access import is_admin, set_admin
from app.battle_archive import save_battles
from app.prestige_goals import save_prestige_goal
from app.skin_collection import set_manual_skin
from app.sqlite_backup import backup_database
from app.trophy_history import save_trophy_points
from test_account_pages import PASSWORD, _csrf

TAG = '#8JADE'
NOW = 1_800_000_000


def _legacy_data(path):
    tables = {
        'brawliprout_accounts': 'id, username, username_key, password_hash, primary_tag, primary_name',
        'brawliprout_sessions': 'token_hash, account_id, expires_at',
        'brawliprout_admins': '*',
        'brawliprout_favorites': '*',
        'account_prestige_goals': '*',
        'account_skin_declarations': '*',
        'battles': '*',
        'account_trophy_points': '*',
        'brawler_trophy_points': '*',
    }
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as connection:
        assert connection.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert connection.execute('PRAGMA foreign_key_check').fetchall() == []
        return {name: connection.execute(f'SELECT {columns} FROM {name}').fetchall() for name, columns in tables.items()}


def test_full_legacy_archive_survives_repeated_migration_and_restoration(tmp_path, archive_path, battlelog, monkeypatch):
    monkeypatch.setattr(accounts, 'time', lambda: NOW)
    token = accounts.new_token()
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.execute('PRAGMA foreign_keys = ON')
        connection.executescript(accounts.SCHEMA)
        connection.executemany(
            '''INSERT INTO brawliprout_accounts (id, username, username_key, password_hash, primary_tag, primary_name)
               VALUES (?, ?, ?, ?, ?, ?)''',
            [(3, 'Ancien', 'ancien', accounts.PASSWORDS.hash(PASSWORD), TAG, 'Jade de test'),
             (9, 'Seconde', 'seconde', accounts.PASSWORDS.hash(PASSWORD), None, None)],
        )
        connection.execute('INSERT INTO brawliprout_sessions VALUES (?, 3, ?)',
                           (accounts._digest(token), NOW + accounts.SESSION_SECONDS))
        connection.execute("INSERT INTO brawliprout_favorites VALUES (3, '#ABC', 'Un favori')")
    assert set_admin(archive_path, 'Ancien', enabled=True) == 3
    save_prestige_goal(archive_path, TAG, 16000001, 'Colt', 2, account_id=3)
    set_manual_skin(archive_path, TAG, 29000002, owned=True, account_id=3)
    save_battles(archive_path, TAG, battlelog['items'])
    save_trophy_points(archive_path, TAG, {
        'trophies': 12345, 'brawlers': [{'id': 16000001, 'name': 'COLT', 'trophies': 840, 'prestigeLevel': 0}],
    })

    original = _legacy_data(archive_path)
    for _ in range(2):
        email_verification.migrate_email_verification(archive_path)
        state = AccountDeletion(archive_path, clock=lambda: NOW).state(token)
        assert state.blocked and state.pending is None
        assert _legacy_data(archive_path) == original

    snapshot, restored = tmp_path / 'snapshot.sqlite3', tmp_path / 'restauree.sqlite3'
    backup_database(archive_path, snapshot)
    backup_database(snapshot, restored)
    assert _legacy_data(archive_path) == _legacy_data(restored) == original
    assert is_admin(restored, 3) and not is_admin(restored, 9)
    assert accounts.read_account(restored, token).primary_tag == TAG
    assert accounts.authenticate(restored, 'Ancien', PASSWORD)
    with accounts._read_accounts(restored) as connection:
        assert connection.execute('SELECT email, email_verified_at FROM brawliprout_accounts').fetchall() == [
            (None, None), (None, None),
        ]


@pytest.mark.parametrize(('peer', 'expected_ip'), [
    ('172.31.240.2', '198.51.100.27'),
    ('172.31.240.3', '172.31.240.3'),
])
def test_login_rate_limit_uses_client_ip_only_from_the_trusted_proxy(client_factory, archive_path, peer, expected_ip):
    client_factory()
    proxy = ProxyHeadersMiddleware(main.app, trusted_hosts='172.31.240.2')
    with TestClient(proxy, base_url='https://testserver', client=(peer, 50000),
                    headers={'X-Forwarded-For': '198.51.100.27', 'X-Forwarded-Proto': 'https'}) as browser:
        form = browser.get('/connexion')
        response = browser.post('/connexion', data={'csrf_token': _csrf(form), 'username': 'Fictif', 'password': PASSWORD})
    assert response.status_code == 401
    with accounts._read_accounts(archive_path) as connection:
        subjects = {subject for (subject,) in connection.execute('SELECT subject FROM brawliprout_attempt_limits')}
    assert subjects == {accounts._digest(f'connexion:ip:{expected_ip}'), accounts._digest('connexion:pseudo:fictif')}
