import asyncio
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest

from app import account_pages, accounts, email_verification
from app.account_deletion import LAST_ADMIN_MESSAGE, AccountDeletion
from app.admin_access import is_admin, set_admin
from app.battle_archive import read_archive, save_battles
from app.collection import _collect_cycle
from app.email_verification import ACCOUNT_DELETION, CODE_SECONDS, EMAIL_CHECK_LIMIT, RESEND_SECONDS
from app.email_verification import PasswordResetVerification, RegistrationEmailVerification
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from app.skin_collection import read_skin_collection, save_profile_skins, set_manual_skin
from app.trophy_history import save_trophy_points
from test_account_pages import PASSWORD
from test_account_settings import LOGIN, NEW_PASSWORD, OLD_EMAIL, PATH, SERVICE_IP, USER
from test_account_settings import _account, _advance_to_new_address, _login, _password_change, _post, _start_email, settings_client
from test_password_reset import _browser, _edit
from test_primary_collect import JADE, assert_collected_once, choose_profile, player_reply
from test_registration_pages import _snapshot, _wrong

FORM = PATH + "?modifier=suppression"
HOME = "/?compte=supprime"
WORD = "SUPPRIMER"
COLT, SKIN = 16000001, 29000002
RESET_FIELD = "brawliprout_email_verifications"
DELETION_TABLE = "brawliprout_account_deletions"


def _delete_post(client, page, action, **fields):
    csrf = re.search(r'name="deletion_csrf" value="([^"]+)"', page.text)
    if csrf:
        fields.setdefault("deletion_csrf", csrf[1])
    return _post(client, page, action, **fields)


def _start(client):
    return _delete_post(client, client.get(FORM), "start_deletion", current_password=PASSWORD)


def _confirm(client, page, code, word=WORD):
    return _delete_post(client, page, "confirm_deletion", code=code, confirmation=word)


def test_verified_deletion_erases_private_data_and_allows_clean_reregistration(
    settings_client, archive_path, registration_mailer, battlelog,
):
    client, clock, _ = settings_client
    peer_id, peer_token = _account(archive_path, "camille@example.net", name="Camille")
    account_id, seeded = _account(archive_path, OLD_EMAIL)
    for owner, token, favorite, target in [(account_id, seeded, "#COLT", 3), (peer_id, peer_token, "#MATHIS", 4)]:
        assert accounts.save_primary_profile(archive_path, token, JADE, "Jade")
        assert accounts.set_favorite(archive_path, token, favorite, name=favorite)
        save_prestige_goal(archive_path, JADE, COLT, "Colt", target, account_id=owner)
        set_manual_skin(archive_path, JADE, SKIN, owned=True, account_id=owner)
    for name in (USER, "Camille"):
        set_admin(archive_path, name, enabled=True)
    shared_battle = battlelog["items"][:1]
    save_battles(archive_path, JADE, shared_battle)
    brawler = {"id": COLT, "name": "COLT", "trophies": 1200, "prestigeLevel": 1, "skin": {"id": SKIN}}
    profile = {"tag": JADE, "trophies": 30000, "brawlers": [brawler]}
    save_trophy_points(archive_path, JADE, profile)
    save_profile_skins(archive_path, JADE, profile)
    save_prestige_goal(archive_path, JADE, COLT, "Colt", 2)

    token = _login(client)
    other = _browser()
    _login(other)
    assert _start_email(client).status_code == 303
    clock.now += RESEND_SECONDS
    recovery = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    reset_context = accounts.new_token()
    recovery.deliver(recovery.prepare(OLD_EMAIL, context=reset_context, ip=SERVICE_IP))
    clock.now += RESEND_SECONDS
    registration = RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    registration.request_code(OLD_EMAIL, context=accounts.new_token(), ip=SERVICE_IP)
    clock.now += RESEND_SECONDS

    entry = client.get(FORM)
    assert "Recevoir un code de suppression" in entry.text and accounts.read_account(archive_path, token)
    bypass = _delete_post(client, entry, "delete_legacy", current_password=PASSWORD, confirmation=WORD)
    assert bypass.status_code == 409 and accounts.read_account(archive_path, token)
    assert _start(client).status_code == 303
    page = client.get(FORM)
    email, code = registration_mailer.deletion_codes[-1]
    assert email == OLD_EMAIL and not re.search(rf"\b{code}\b", page.text) and OLD_EMAIL not in page.text
    assert _snapshot(archive_path, f"SELECT length(code_mac), owner_account_id FROM {RESET_FIELD} WHERE purpose = ?",
                     (ACCOUNT_DELETION,)) == [(32, account_id)]
    rate_query = "SELECT action, subject, occurred_at FROM brawliprout_email_rate_events"
    quota = set(_snapshot(archive_path, rate_query))
    assert quota

    response = _confirm(client, page, code)
    assert response.status_code == 303 and response.headers["location"] == HOME
    expired_cookies = response.headers.get_list("set-cookie")
    for name in (account_pages.SESSION_COOKIE, account_pages.FORM_COOKIE, account_pages.REGISTRATION_COOKIE,
                 account_pages.CHALLENGE_COOKIE, account_pages.RESET_CONTEXT_COOKIE, account_pages.RESET_REQUEST_COOKIE):
        assert any(header.startswith(f'{name}=""') and "Max-Age=0" in header for header in expired_cookies)
    assert client.cookies.get(account_pages.SESSION_COOKIE) is None
    assert "Ton compte Brawliprout a été supprimé" in client.get(HOME).text
    assert client.get(PATH, follow_redirects=False).headers["location"] == LOGIN
    assert other.get(PATH, follow_redirects=False).headers["location"] == LOGIN
    assert _confirm(other, page, code).headers["location"] == LOGIN
    assert registration_mailer.deletion_notifications == [OLD_EMAIL]

    assert _snapshot(archive_path, "SELECT id, username FROM brawliprout_accounts") == [(peer_id, "Camille")]
    for table in ("brawliprout_sessions", "brawliprout_admins", "brawliprout_favorites", "account_prestige_goals",
                  "account_skin_declarations", "brawliprout_account_email_changes", DELETION_TABLE):
        assert _snapshot(archive_path, f"SELECT * FROM {table} WHERE account_id = ?", (account_id,)) == []
    assert _snapshot(archive_path, f"SELECT * FROM {RESET_FIELD} WHERE owner_account_id = ? OR email_key = ?",
                     (account_id, OLD_EMAIL)) == []
    assert _snapshot(archive_path, "PRAGMA foreign_key_check") == []
    assert quota <= set(_snapshot(archive_path, rate_query))
    assert is_admin(archive_path, peer_id)
    assert accounts.read_favorites(archive_path, peer_id) == [accounts.FavoritePlayer("#MATHIS", "#MATHIS")]
    assert read_prestige_goals(archive_path, JADE, account_id=peer_id)[0].target_prestige == 4
    assert read_skin_collection(archive_path, JADE, account_id=peer_id)[SKIN].declared
    assert read_skin_collection(archive_path, JADE)[SKIN].seen_on_profile
    assert read_prestige_goals(archive_path, JADE)[0].target_prestige == 2
    assert read_archive(archive_path, JADE) == (1, shared_battle)
    assert _snapshot(archive_path, "SELECT player_tag, trophies FROM account_trophy_points") == [(JADE, 30000)]
    assert _snapshot(archive_path, "SELECT player_tag, brawler_id, trophies FROM brawler_trophy_points") == [(JADE, COLT, 1200)]

    clock.now += RESEND_SECONDS
    context = accounts.new_token()
    request = registration.request_code(OLD_EMAIL.upper(), context=context, ip=SERVICE_IP)
    new_token = registration.complete_registration(
        request.token, registration_mailer.messages[-1][1], context=context, ip=SERVICE_IP,
        username=USER, password=NEW_PASSWORD,
    )
    new_account = accounts.read_account(archive_path, new_token)
    assert new_account.id == account_id and new_account.primary_tag is None
    assert not is_admin(archive_path, new_account.id) and not accounts.read_favorites(archive_path, new_account.id)
    assert accounts.read_account(archive_path, token) is None
    assert accounts.save_primary_profile(archive_path, new_token, JADE, "Jade")
    with pytest.raises(accounts.AccountScopeExpired):
        save_prestige_goal(archive_path, JADE, COLT, "Colt", 5, account_id=account_id, session_token=token)
    with pytest.raises(accounts.AccountScopeExpired):
        set_manual_skin(archive_path, JADE, SKIN, owned=True, account_id=account_id, session_token=seeded)
    assert read_prestige_goals(archive_path, JADE, account_id=account_id) == []
    assert not read_skin_collection(archive_path, JADE, account_id=account_id)[SKIN].declared


def test_legacy_deletion_requires_csrf_password_and_exact_word_without_email(
    settings_client, archive_path, registration_mailer, monkeypatch,
):
    client, _, _ = settings_client
    monkeypatch.delenv("BRAWL_EMAIL_CODE_SECRET")
    _account(archive_path)
    token = _login(client)
    page = client.get(FORM)
    assert "Recevoir un code" not in page.text and "Ton compte Brawl Stars" in page.text
    assert 'pattern="SUPPRIMER"' in page.text and "Annuler" in page.text
    assert _post(client, page, "delete_legacy", csrf_token="invalide", current_password=PASSWORD,
                 confirmation=WORD).status_code == 403
    assert _post(client, page, "delete_legacy", current_password=PASSWORD, confirmation="supprimer").status_code == 400
    assert _post(client, page, "delete_legacy", current_password="erreur", confirmation=WORD).status_code == 403
    assert accounts.read_account(archive_path, token)
    assert _post(client, page, "delete_legacy", current_password=PASSWORD, confirmation=WORD).headers["location"] == HOME
    assert not accounts.read_account(archive_path, token)
    assert not registration_mailer.deletion_codes and not registration_mailer.deletion_notifications


def test_email_migration_links_pending_recovery_and_change_on_an_older_base(
    settings_client, archive_path, registration_mailer,
):
    client, clock, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    _login(client)
    assert _start_email(client).status_code == 303
    clock.now += RESEND_SECONDS
    recovery = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    recovery.deliver(recovery.prepare(OLD_EMAIL, context=accounts.new_token(), ip=SERVICE_IP))
    previous = _snapshot(archive_path, f"SELECT token_hash, purpose, code_mac, state FROM {RESET_FIELD}")
    _edit(archive_path, "DROP INDEX brawliprout_email_verification_owner")
    _edit(archive_path, f"ALTER TABLE {RESET_FIELD} DROP COLUMN owner_account_id")

    for _ in range(2):
        email_verification.migrate_email_verification(archive_path)
    assert _snapshot(archive_path, f"SELECT token_hash, purpose, code_mac, state FROM {RESET_FIELD}") == previous
    assert _snapshot(archive_path, f"SELECT owner_account_id FROM {RESET_FIELD}") == [(account_id,), (account_id,)]
    assert _snapshot(archive_path, "PRAGMA foreign_key_check") == []


def test_deletion_code_expires_is_session_bound_and_can_be_cancelled(
    settings_client, archive_path, registration_mailer,
):
    client, clock, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    token = _login(client)
    alternative = _browser()
    _login(alternative)
    assert _start(client).status_code == 303
    first = registration_mailer.deletion_codes[-1][1]
    page = client.get(FORM)
    assert _post(alternative, alternative.get(FORM), "confirm_deletion", code=first, confirmation=WORD).status_code == 409
    assert _post(client, page, "confirm_deletion", deletion_csrf="invalide", code=first, confirmation=WORD).status_code == 403
    assert _confirm(client, page, first, "SUPPRIMER ").status_code == 400
    assert _confirm(client, page, _wrong(first)).status_code == 422
    cooldown = _delete_post(client, page, "send_deletion")
    assert cooldown.status_code == 429 and cooldown.headers["retry-after"] == str(RESEND_SECONDS)
    clock.now += CODE_SECONDS
    assert _confirm(client, page, first).status_code == 410
    assert _delete_post(client, client.get(FORM), "send_deletion").status_code == 303
    latest = registration_mailer.deletion_codes[-1][1]
    assert first != latest and _confirm(client, client.get(FORM), first).status_code == 422
    cancellation = _delete_post(client, client.get(FORM), "cancel_deletion")
    assert cancellation.status_code == 303 and "suppression-annulee" in cancellation.headers["location"]
    assert _confirm(client, page, latest).status_code == 409
    assert _snapshot(archive_path, f"SELECT state FROM {RESET_FIELD} WHERE purpose = ?", (ACCOUNT_DELETION,)) == [
        ("retired",), ("retired",),
    ]
    assert accounts.read_account(archive_path, token) and not registration_mailer.deletion_notifications


def test_resending_a_deletion_code_does_not_reset_the_number_of_attempts(
    settings_client, archive_path, registration_mailer,
):
    client, clock, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    token = _login(client)
    assert _start(client).status_code == 303
    first = registration_mailer.deletion_codes[-1][1]
    page = client.get(FORM)
    for _ in range(EMAIL_CHECK_LIMIT):
        assert _confirm(client, page, _wrong(first)).status_code == 422

    clock.now += RESEND_SECONDS
    assert _delete_post(client, client.get(FORM), "send_deletion").status_code == 303
    attempt = _confirm(client, client.get(FORM), registration_mailer.deletion_codes[-1][1])
    assert attempt.status_code == 429 and int(attempt.headers["retry-after"]) > 0
    assert accounts.read_account(archive_path, token) and not registration_mailer.deletion_notifications


def test_rotating_the_session_during_a_password_change_invalidates_the_deletion_code(
    settings_client, archive_path, registration_mailer,
):
    client, _, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    old_token = _login(client)
    assert _start(client).status_code == 303
    page = client.get(FORM)
    code = registration_mailer.deletion_codes[-1][1]
    assert _password_change(client).status_code == 303
    assert not accounts.read_account(archive_path, old_token)
    assert _snapshot(archive_path, f"SELECT * FROM {DELETION_TABLE}") == []
    assert _snapshot(archive_path, f"SELECT state FROM {RESET_FIELD} WHERE purpose = ?", (ACCOUNT_DELETION,)) == [("retired",)]
    assert _post(client, client.get(FORM), "confirm_deletion", confirmation=WORD, code=code).status_code == 409
    assert "Recevoir un code de suppression" in client.get(FORM).text


def test_changing_verified_email_retires_deletion_requests_from_the_old_session(
    settings_client, archive_path, registration_mailer,
):
    client, clock, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    token = _login(client)
    assert _start(client).status_code == 303
    page = client.get(FORM)
    code = registration_mailer.deletion_codes[-1][1]
    clock.now += RESEND_SECONDS
    new_code = _advance_to_new_address(client, registration_mailer)
    assert _post(client, client.get(PATH), "confirm_email", code=new_code).status_code == 303
    assert not accounts.read_account(archive_path, token)
    assert _confirm(client, page, code).status_code == 403
    assert _snapshot(archive_path, f"SELECT state FROM {RESET_FIELD} WHERE purpose = ?", (ACCOUNT_DELETION,)) == [("retired",)]
    assert _snapshot(archive_path, f"SELECT * FROM {DELETION_TABLE}") == []


def test_last_administrator_remains_after_two_simultaneous_confirmations(
    settings_client, archive_path, registration_mailer,
):
    client, _, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    set_admin(archive_path, USER, enabled=True)
    _login(client)
    assert LAST_ADMIN_MESSAGE in client.get(FORM).text
    assert _start(client).status_code == 409 and not registration_mailer.deletion_codes

    _account(archive_path, "camille@example.net", name="Camille")
    set_admin(archive_path, "Camille", enabled=True)
    second = _browser()
    _login(second, name="Camille")
    confirmations = []
    for browser in (client, second):
        assert _start(browser).status_code == 303
        confirmations.append((browser, browser.get(FORM), registration_mailer.deletion_codes[-1][1]))

    barrier = Barrier(2)

    def remove(arguments):
        barrier.wait(5)
        return _confirm(*arguments)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(remove, confirmations))
    assert sorted(response.status_code for response in responses) == [303, 409]
    assert LAST_ADMIN_MESSAGE in next(response.text for response in responses if response.status_code == 409)
    assert len(_snapshot(archive_path, "SELECT account_id FROM brawliprout_admins")) == 1
    assert len(registration_mailer.deletion_notifications) == 1


def test_sqlite_failure_rolls_back_deletion_and_can_retry_with_the_same_code(
    settings_client, archive_path, registration_mailer,
):
    client, _, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    token = _login(client)
    assert accounts.set_favorite(archive_path, token, JADE, name="Jade")
    assert _start(client).status_code == 303
    code = registration_mailer.deletion_codes[-1][1]
    page = client.get(FORM)
    _edit(archive_path, """
        CREATE TRIGGER fail_account_delete BEFORE DELETE ON brawliprout_favorites
        BEGIN SELECT RAISE(ABORT, 'Échec de test'); END
    """)
    assert _confirm(client, page, code).status_code == 503
    assert accounts.read_account(archive_path, token) and accounts.read_favorites(archive_path, account_id)
    assert _snapshot(archive_path, f"SELECT state FROM {RESET_FIELD} WHERE purpose = ?", (ACCOUNT_DELETION,)) == [("sent",)]
    assert not registration_mailer.deletion_notifications
    _edit(archive_path, "DROP TRIGGER fail_account_delete")
    assert _confirm(client, page, code).headers["location"] == HOME
    assert registration_mailer.deletion_notifications == [OLD_EMAIL]


def test_resend_failure_keeps_the_account_and_notification_failure_does_not_restore_it(
    settings_client, archive_path, registration_mailer, caplog,
):
    client, clock, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    token = _login(client)
    registration_mailer.deletion_failure = RuntimeError("Détail confidentiel de test")
    response = _start(client)
    assert response.status_code == 503 and "L’envoi du code a échoué" in response.text
    failed_code = registration_mailer.deletion_codes[-1][1]
    assert _confirm(client, client.get(FORM), failed_code).status_code == 422 and accounts.read_account(archive_path, token)
    clock.now += RESEND_SECONDS
    registration_mailer.deletion_failure = None
    assert _delete_post(client, client.get(FORM), "send_deletion").status_code == 303
    code = registration_mailer.deletion_codes[-1][1]
    registration_mailer.notification_failure = RuntimeError(f"Détail confidentiel de test {code} {OLD_EMAIL}")
    assert _confirm(client, client.get(FORM), code).headers["location"] == HOME
    assert not accounts.read_account(archive_path, token)
    assert registration_mailer.deletion_notifications == [OLD_EMAIL]
    assert "Notification de suppression" in caplog.text
    assert all(value not in caplog.text + response.text for value in ("Détail confidentiel", OLD_EMAIL, code, failed_code))


def test_deletion_wins_over_a_concurrent_password_change(
    settings_client, archive_path, registration_mailer, monkeypatch,
):
    client, _, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    token = _login(client)
    assert _start(client).status_code == 303
    page = client.get(FORM)
    code = registration_mailer.deletion_codes[-1][1]
    other_tab = _browser()
    other_tab.cookies.set(account_pages.SESSION_COOKIE, token)
    verified, resume = Event(), Event()
    hasher_class = type(accounts.PASSWORDS)
    verify = hasher_class.verify

    def pause_after_verify(hasher, password_hash, password):
        result = verify(hasher, password_hash, password)
        verified.set()
        assert resume.wait(5)
        return result

    with monkeypatch.context() as paused, ThreadPoolExecutor(max_workers=1) as pool:
        paused.setattr(hasher_class, "verify", pause_after_verify)
        pending = pool.submit(_password_change, other_tab)
        try:
            assert verified.wait(5)
            assert _confirm(client, page, code).headers["location"] == HOME
        finally:
            resume.set()
        response = pending.result(timeout=5)
    assert response.status_code == 303 and response.headers["location"] == LOGIN
    assert _snapshot(archive_path, "SELECT * FROM brawliprout_accounts") == []
    assert registration_mailer.deletion_notifications == [OLD_EMAIL]
    assert not registration_mailer.password_notifications


def test_collector_stops_only_when_the_last_source_for_the_tag_disappears(
    collector_factory, archive_path, player_reply, monkeypatch,
):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    first = choose_profile(archive_path, USER, JADE)
    second = choose_profile(archive_path, "Camille", JADE)
    collector, requests = collector_factory(player_reply)
    deletion = AccountDeletion(archive_path)

    async def verify_collects_when_followed():
        await _collect_cycle(collector, 600)
        assert_collected_once(requests, JADE)
        previous = read_archive(archive_path, JADE)
        assert previous[0] == 1
        deletion.confirm_legacy(first, PASSWORD, WORD, ip=SERVICE_IP)
        requests.clear()
        await _collect_cycle(collector, 600)
        assert_collected_once(requests, JADE)
        deletion.confirm_legacy(second, PASSWORD, WORD, ip=SERVICE_IP)
        requests.clear()
        await _collect_cycle(collector, 600)
        assert not requests
        assert read_archive(archive_path, JADE) == previous
        monkeypatch.setenv("BRAWL_PLAYER_TAG", JADE)
        await _collect_cycle(collector, 600)
        assert_collected_once(requests, JADE)
        assert read_archive(archive_path, JADE) == previous
        await collector.aclose()

    asyncio.run(verify_collects_when_followed())
