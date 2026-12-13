import re
import sqlite3
from contextlib import closing

import pytest

from app import accounts
from app.account_pages import SESSION_COOKIE
from test_account_pages import PASSWORD
from test_account_settings import PATH, _account, _login, _post, settings_client
from test_password_reset import _browser, _edit

FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:134.0) Gecko/20100101 Firefox/134.0"
CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 15; Phone) Chrome/141.0.0.0 Mobile Safari/537.36"
EDGE_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/141.0.0.0 Safari/537.36 Edg/141.0.0.0"


def _historical_session(path, now):
    token = accounts.new_token()
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(accounts.SCHEMA)
        connection.execute(
            "INSERT INTO brawliprout_accounts (id, username, username_key, password_hash) VALUES (9, 'Ancien', 'ancien', 'historique')",
        )
        connection.execute(
            "INSERT INTO brawliprout_sessions (token_hash, account_id, expires_at) VALUES (?, 9, ?)",
            (accounts._digest(token), now + 900),
        )
    return token


def test_migration_preserves_historical_session_and_unknown_device(settings_client, archive_path):
    client, clock, _ = settings_client
    token = _historical_session(archive_path, clock.now)
    with accounts._write_accounts(archive_path):
        pass
    [original] = accounts.connected_devices(archive_path, token)
    assert original.is_current and original.created_at is None and original.last_activity_at is None
    assert original.browser is None and original.operating_system is None
    assert original.public_id not in {token, accounts._digest(token)}

    client.cookies.set(SESSION_COOKIE, token)
    page = client.get(PATH)
    assert page.status_code == 200 and "Appareil inconnu" in page.text and "Date inconnue" in page.text
    assert "Session actuelle" in page.text
    with accounts._write_accounts(archive_path):
        pass
    [active] = accounts.connected_devices(archive_path, token)
    assert active.public_id == original.public_id and active.last_activity_at == clock.now
    assert active.created_at is None and accounts.read_account(archive_path, token).id == 9


def test_session_migration_rolls_back_if_an_identifier_cannot_be_generated(settings_client, archive_path, monkeypatch):
    _, clock, _ = settings_client
    token = _historical_session(archive_path, clock.now)

    def fail(_):
        raise RuntimeError("Échec simulé de la migration")

    with monkeypatch.context() as broken:
        broken.setattr(accounts, "token_urlsafe", fail)
        with pytest.raises(RuntimeError, match="Échec simulé"):
            with accounts._write_accounts(archive_path):
                pass
    with accounts._read_accounts(archive_path) as connection:
        assert [row[1] for row in connection.execute("PRAGMA table_info(brawliprout_sessions)")] == [
            "token_hash", "account_id", "expires_at",
        ]
    assert accounts.read_account(archive_path, token).username == "Ancien"
    with accounts._write_accounts(archive_path):
        pass
    assert len(accounts.connected_devices(archive_path, token)) == 1


def test_returning_to_the_current_release_assigns_an_identifier_to_older_logins(settings_client, archive_path):
    client, clock, _ = settings_client
    account_id, token = _account(archive_path)
    old_login = accounts.new_token()
    _edit(archive_path, "INSERT INTO brawliprout_sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
          (accounts._digest(old_login), account_id, clock.now + accounts.SESSION_SECONDS))
    client.cookies.set(SESSION_COOKIE, token)
    page = client.get(PATH)
    created_during_rollback = accounts.connected_devices(archive_path, old_login)[0]
    assert len(created_during_rollback.public_id) == 22 and created_during_rollback.created_at is None
    assert created_during_rollback.public_id in page.text
    assert _post(client, page, "revoke_device", session_id=created_during_rollback.public_id).status_code == 303
    assert accounts.read_account(archive_path, old_login) is None and accounts.read_account(archive_path, token)


@pytest.mark.parametrize(("agent", "browser", "system", "kind"), [
    (FIREFOX_LINUX, "Firefox", "Linux", "desktop"),
    (CHROME_ANDROID, "Chrome", "Android", "phone"),
    (EDGE_WINDOWS, "Edge", "Windows", "desktop"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 11_0) Version/18.0 Safari/605.1.15", "Safari", "macOS", "desktop"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Mobile/15E148 Safari/604.1", "Safari", "iOS", "phone"),
    ("Mozilla/5.0 (iPad; CPU OS 18_0) CriOS/141.0.0.0 Mobile/15E148 Safari/604.1", "Chrome", "iOS", "tablet"),
    ("Agent indéterminé", None, None, None),
])
def test_user_agents_only_produce_coarse_metadata(agent, browser, system, kind):
    assert accounts.session_device(agent) == accounts.SessionDevice(browser, system, kind)


def test_settings_display_only_active_devices_with_current_first(settings_client, archive_path):
    client, clock, _ = settings_client
    _, seeded = _account(archive_path)
    accounts.end_session(archive_path, seeded)
    client.headers["User-Agent"] = FIREFOX_LINUX
    current = _login(client)
    clock.now += 10
    other = _browser()
    other.headers["User-Agent"] = CHROME_ANDROID
    android = _login(other)
    expired = accounts.authenticate(archive_path, "Matfives", PASSWORD, device=accounts.session_device(EDGE_WINDOWS))
    assert expired
    _edit(archive_path, "UPDATE brawliprout_sessions SET expires_at = ? WHERE token_hash = ?", (clock.now, accounts._digest(expired)))
    page = client.get(PATH)
    assert page.text.count("Session actuelle") == 1
    assert page.text.index("Firefox") < page.text.index("Chrome")
    assert "Linux" in page.text and "Android" in page.text and "Edge" not in page.text
    assert all(value not in page.text for value in (FIREFOX_LINUX, CHROME_ANDROID, current, android, accounts._digest(android)))
    [public_id] = re.findall(r'name="session_id" value="([^"]+)"', page.text)
    assert public_id == accounts.connected_devices(archive_path, android)[0].public_id
    assert FIREFOX_LINUX.encode() not in archive_path.read_bytes()


def test_activity_is_throttled_and_does_not_extend_expiration(settings_client, archive_path):
    client, clock, _ = settings_client
    _account(archive_path)
    token = _login(client)
    start = clock.now
    assert accounts.connected_devices(archive_path, token)[0].last_activity_at == start
    clock.now = start + accounts.ACTIVITY_INTERVAL_SECONDS - 1
    assert client.get(PATH).status_code == 200
    assert accounts.connected_devices(archive_path, token)[0].last_activity_at == start
    clock.now += 1
    assert client.get("/").status_code == 200
    recorded = clock.now
    assert accounts.connected_devices(archive_path, token)[0].last_activity_at == recorded
    clock.now = start + accounts.SESSION_SECONDS
    assert client.get(PATH, follow_redirects=False).status_code == 303
    with accounts._read_accounts(archive_path) as connection:
        assert connection.execute(
            "SELECT expires_at, last_activity_at FROM brawliprout_sessions WHERE token_hash = ?",
            (accounts._digest(token),),
        ).fetchone() == (start + accounts.SESSION_SECONDS, recorded)


def test_individual_and_global_revocation_never_touch_other_accounts(settings_client, archive_path):
    client, _, _ = settings_client
    _account(archive_path)
    _account(archive_path, name="Camille")
    token = _login(client)
    card = _browser()
    revoked = _login(card)
    secondary = _login(_browser())
    foreign_client = _browser()
    foreign = _login(foreign_client, name="Camille")
    page = client.get(PATH)
    current_id = accounts.connected_devices(archive_path, token)[0].public_id
    foreign_id = accounts.connected_devices(archive_path, foreign)[0].public_id
    target_id = accounts.connected_devices(archive_path, revoked)[0].public_id
    assert target_id in page.text and foreign_id not in page.text
    assert _post(client, page, "revoke_device", session_id=target_id, csrf_token="invalide").status_code == 403
    assert _post(client, page, "revoke_device", session_id=foreign_id).status_code == 404
    assert _post(client, page, "revoke_device", session_id=current_id).status_code == 404
    assert accounts.read_account(archive_path, revoked) is not None
    response = _post(client, page, "revoke_device", session_id=target_id)
    assert response.status_code == 303 and "appareil-deconnecte" in response.headers["location"]
    assert card.get(PATH, follow_redirects=False).status_code == 303

    confirm = client.get(PATH + "?modifier=appareils")
    assert "Confirmer la déconnexion" in confirm.text
    assert accounts.read_account(archive_path, secondary) is not None
    assert _post(client, confirm, "revoke_devices").status_code == 400
    assert _post(client, confirm, "revoke_devices", confirmation="1").status_code == 303
    assert len(accounts.connected_devices(archive_path, token)) == 1
    assert accounts.read_account(archive_path, secondary) is None
    assert accounts.read_account(archive_path, foreign) is not None and client.get(PATH).status_code == 200
