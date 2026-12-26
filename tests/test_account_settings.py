import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier, Event
from types import SimpleNamespace

import pytest

from app import account_pages, accounts, email_verification, settings_pages
from app.account_pages import SESSION_COOKIE
from app.account_security import EMAIL_ADD, EMAIL_NEW, EMAIL_OLD, AccountSecurity
from app.admin_access import is_admin, set_admin
from app.battle_archive import read_archive, save_battles
from app.email_verification import CODE_SECONDS, EMAIL_CONTEXT_SECONDS, RESEND_SECONDS
from app.email_verification import EmailCodeDeliveryError, PasswordResetVerification, RegistrationEmailVerification
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from app.skin_collection import read_skin_collection, set_manual_skin
from test_account_pages import PASSWORD, _csrf, _enter
from test_password_reset import _browser, _edit
from test_registration_pages import _snapshot, _wrong

PATH = "/parametres"
SERVICE_IP = "192.0.2.1"
USER = "Matfives"
OLD_EMAIL = "ancienne@example.com"
NEW_EMAIL = "nouvelle@example.net"
NEW_PASSWORD = "autre-phrase-fictive-pour-les-tests"
LOGIN = "/connexion?retour=parametres"
SELECT_ACCOUNT = "SELECT email, email_key, email_verified_at FROM brawliprout_accounts WHERE id = {}"


@pytest.fixture
def settings_client(client_factory, monkeypatch):
    client, requests = client_factory()
    clock = SimpleNamespace(now=1_800_000_000)
    monkeypatch.setattr(accounts, "time", lambda: clock.now)
    monkeypatch.setattr(account_pages, "time", lambda: clock.now)
    monkeypatch.setattr(settings_pages, "time", lambda: clock.now)
    return client, clock, requests


def _account(path, email=None, *, name=USER):
    token = accounts.create_account(path, name, PASSWORD)
    account_id = accounts.read_account(path, token).id
    if email:
        email_verification.migrate_email_verification(path)
        _edit(path, "UPDATE brawliprout_accounts SET email = ?, email_key = ?, email_verified_at = ? WHERE id = ?",
              (email, email.casefold(), 1_799_999_900, account_id))
    return account_id, token


def _page_fields(page):
    section = page.text.split('<section class="account-settings"', 1)[1]
    fields = {"csrf_token": _csrf(SimpleNamespace(text=section))}
    change = re.search(r'name="change_csrf" value="([^"]+)"', section)
    if change:
        fields["change_csrf"] = change[1]
    return fields


def _post(client, page, action, **fields):
    return client.post(PATH, data={**_page_fields(page), "action": action, **fields}, follow_redirects=False)


def _start_email(client, email=NEW_EMAIL, password=PASSWORD):
    return _post(client, client.get(PATH + "?modifier=email"), "start_email", email=email, current_password=password)


def _password_change(client, password=NEW_PASSWORD, current_password=PASSWORD, **fields):
    form = client.get(PATH + "?modifier=mot-de-passe")
    return _post(client, form, "password", **{
        "current_password": current_password, "password": password, "password_confirmation": password, **fields,
    })


def _login(client, name=USER, password=PASSWORD):
    page = client.get(LOGIN)
    response = client.post(
        "/connexion", data={"username": name, "password": password, "csrf_token": _csrf(page), "retour": "parametres"},
        follow_redirects=False,
    )
    assert response.status_code == 303 and response.headers["location"] == PATH
    return client.cookies.get(SESSION_COOKIE) or client.cookies.get("__Host-" + SESSION_COOKIE)


def _advance_to_new_address(client, mailer):
    assert _start_email(client).status_code == 303
    assert _post(client, client.get(PATH), "confirm_email", code=mailer.settings_codes[-1][1]).status_code == 303
    assert _post(client, client.get(PATH), "send_email").status_code == 303
    return mailer.settings_codes[-1][1]


def test_settings_are_private_and_return_to_settings_after_login(settings_client, archive_path, monkeypatch):
    client, _, requests = settings_client
    _account(archive_path)
    monkeypatch.setenv("BRAWL_UMAMI_ENABLED", "1")
    monkeypatch.setenv("BRAWL_UMAMI_WEBSITE_ID", "4341fb32-ff83-4afa-9955-2901b45ffe2e")
    monkeypatch.setenv("BRAWL_UMAMI_DOMAINS", "testserver")
    for response in (client.get(PATH, follow_redirects=False), client.post(PATH, data={}, follow_redirects=False)):
        assert response.status_code == 303 and response.headers["location"] == LOGIN
        assert response.headers["cache-control"] == "no-store"
    assert 'id="brawl-analytics"' in client.get("/").text

    token = _login(client)
    page = client.get(PATH)
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "Paramètres du compte" in page.text and "Pseudo BSTracker" in page.text
    assert 'href="/parametres"' in page.text and "Aucun profil principal sélectionné" in page.text
    assert "Ajouter une adresse email" in page.text and "Modifier mon mot de passe" in page.text
    assert 'name="current_password"' not in page.text and 'id="brawl-analytics"' not in page.text
    assert token not in page.text and requests == []
    email_form = client.get(PATH + "?modifier=email")
    password_form = client.get(PATH + "?modifier=mot-de-passe")
    assert 'name="email"' in email_form.text and 'name="password_confirmation"' not in email_form.text
    assert 'name="password_confirmation"' in password_form.text and 'name="email"' not in password_form.text


def test_legacy_admin_adds_an_email_and_keeps_all_account_data(settings_client, archive_path, registration_mailer, battlelog):
    client, clock, _ = settings_client
    account_id, seeded_session = _account(archive_path)
    assert set_admin(archive_path, USER, enabled=True) == account_id
    assert accounts.save_primary_profile(archive_path, seeded_session, "#8JADE", "Jade")
    assert accounts.set_favorite(archive_path, seeded_session, "#CAM", name="Camille")
    save_prestige_goal(archive_path, "#8JADE", 16000001, "Colt", 3, account_id=account_id)
    set_manual_skin(archive_path, "#8JADE", 29000002, owned=True, account_id=account_id)
    save_battles(archive_path, "#8JADE", battlelog["items"][:1])
    token = _login(client)
    initial = client.get(PATH)
    assert "Adresse email non renseignée" in initial.text and "/joueurs/8JADE" in initial.text
    assert "Jade" in initial.text and "Administration" in initial.text

    assert _start_email(client).status_code == 303
    recipient, code, previous = registration_mailer.settings_codes[-1]
    assert (recipient, previous) == (NEW_EMAIL, False)
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id)) == [(None, None, None)]
    pending = client.get(PATH)
    assert "Vérifie la nouvelle adresse" in pending.text and "n••••@example.net" in pending.text
    assert all(value not in pending.text for value in (NEW_EMAIL, PASSWORD, code, token))
    assert _snapshot(archive_path, "SELECT purpose, length(code_mac) FROM brawliprout_email_verifications") == [(EMAIL_ADD, 32)]
    response = _post(client, pending, "confirm_email", code=code)
    assert response.status_code == 303 and response.headers["location"] == PATH + "?etat=email-ajoute"
    assert NEW_EMAIL not in response.headers["location"]
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id)) == [(NEW_EMAIL, NEW_EMAIL, clock.now)]
    assert _post(client, pending, "confirm_email", code=code).status_code == 403
    assert client.cookies[SESSION_COOKIE] != token
    assert accounts.read_account(archive_path, token) is None
    assert accounts.read_account(archive_path, seeded_session) is None

    after = client.get(response.headers["location"])
    assert "Vérifiée" in after.text and "n••••@example.net" in after.text
    assert client.get("/admin").status_code == 200 and is_admin(archive_path, account_id)
    assert accounts.read_account(archive_path, client.cookies[SESSION_COOKIE]).primary_tag == "#8JADE"
    assert accounts.read_favorites(archive_path, account_id) == [accounts.FavoritePlayer("#CAM", "Camille")]
    assert read_prestige_goals(archive_path, "#8JADE", account_id=account_id)[0].target_prestige == 3
    assert read_skin_collection(archive_path, "#8JADE", account_id=account_id)[29000002].declared
    assert read_archive(archive_path, "#8JADE") == (1, battlelog["items"][:1])
    clock.now += RESEND_SECONDS
    reset = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    reset.deliver(reset.prepare(NEW_EMAIL, context=accounts.new_token(), ip=SERVICE_IP))
    assert [email for email, _ in registration_mailer.reset_messages] == [NEW_EMAIL]


def test_changing_verified_email_requires_distinct_codes_and_rotates_the_session(
    settings_client, archive_path, registration_mailer, monkeypatch,
):
    client, clock, _ = settings_client
    account_id, other_session = _account(archive_path, OLD_EMAIL)
    token = _login(client)
    recovery = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    recovery_context = accounts.new_token()
    reset = recovery.prepare(OLD_EMAIL, context=recovery_context, ip=SERVICE_IP)
    recovery.deliver(reset)
    clock.now += RESEND_SECONDS
    numbers = iter((42, 42, 73))
    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda _: next(numbers))
    assert _start_email(client).status_code == 303
    old_form = client.get(PATH)
    assert "Confirme l’adresse actuelle" in old_form.text
    assert registration_mailer.settings_codes == [(OLD_EMAIL, "000042", True)]
    assert _post(client, old_form, "confirm_email", code="000000").status_code == 422
    partial = _post(client, old_form, "confirm_email", code="000042")
    assert partial.status_code == 303
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == OLD_EMAIL
    assert len(registration_mailer.settings_codes) == 1 and not registration_mailer.email_notifications
    assert accounts.read_account(archive_path, other_session) is not None
    new_form = client.get(partial.headers["location"])
    assert "L’adresse actuelle est confirmée." in new_form.text
    assert _post(client, old_form, "confirm_email", code="000042").status_code == 403
    assert _post(client, new_form, "send_email").status_code == 303
    assert registration_mailer.settings_codes == [(OLD_EMAIL, "000042", True), (NEW_EMAIL, "000073", False)]
    confirmation = client.get(PATH)
    assert _post(client, confirmation, "confirm_email", code="000042").status_code == 422
    response = _post(client, confirmation, "confirm_email", code="000073")
    assert response.status_code == 303 and response.headers["location"] == PATH + "?etat=email-modifie"
    assert client.cookies[SESSION_COOKIE] != token
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id)) == [(NEW_EMAIL, NEW_EMAIL, clock.now)]
    assert accounts.read_account(archive_path, token) is None and accounts.read_account(archive_path, other_session) is None
    assert accounts.read_account(archive_path, client.cookies[SESSION_COOKIE]).id == account_id
    assert _page_fields(client.get(PATH + "?modifier=email"))["csrf_token"] != _page_fields(confirmation)["csrf_token"]
    assert registration_mailer.email_notifications == [OLD_EMAIL, NEW_EMAIL]
    assert recovery.confirm(reset.request.token, reset.code, context=recovery_context, ip=SERVICE_IP, password=NEW_PASSWORD).email is None


def test_addresses_are_unique_at_start_and_at_commit(settings_client, archive_path, registration_mailer):
    client, _, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    other_id, _ = _account(archive_path, "utilisee@example.com", name="Camille")
    _login(client)
    used = _start_email(client, "UTILISEE@example.com")
    assert used.status_code == 409 and "Cette adresse email est déjà utilisée" in used.text
    assert not registration_mailer.settings_codes
    code = _advance_to_new_address(client, registration_mailer)
    _edit(archive_path, "UPDATE brawliprout_accounts SET email = ?, email_key = ? WHERE id = ?",
          (NEW_EMAIL, NEW_EMAIL, other_id))
    conflict = _post(client, client.get(PATH), "confirm_email", code=code)
    assert conflict.status_code == 409
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == OLD_EMAIL
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(other_id))[0][0] == NEW_EMAIL
    assert not registration_mailer.email_notifications


def test_code_expiry_renvoi_and_expiration_of_the_whole_change(settings_client, archive_path, registration_mailer):
    client, clock, _ = settings_client
    account_id, _ = _account(archive_path)
    _login(client)
    start = clock.now
    assert _start_email(client).status_code == 303
    code = registration_mailer.settings_codes[-1][1]
    pending = client.get(PATH)
    denied = _post(client, pending, "send_email")
    assert denied.status_code == 429 and denied.headers["Retry-After"] == "60"
    clock.now = start + CODE_SECONDS
    assert _post(client, pending, "confirm_email", code=code).status_code == 410
    assert _post(client, pending, "send_email").status_code == 303
    latest = registration_mailer.settings_codes[-1][1]
    assert latest != code
    pending = client.get(PATH)
    assert _post(client, pending, "confirm_email", code=code).status_code == 422
    clock.now = start + EMAIL_CONTEXT_SECONDS
    assert _post(client, pending, "confirm_email", code=latest).status_code == 409
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id)) == [(None, None, None)]


def test_cancelling_after_the_old_confirmation_leaves_the_old_email(settings_client, archive_path, registration_mailer):
    client, _, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    _login(client)
    code = _advance_to_new_address(client, registration_mailer)
    form = client.get(PATH)
    assert _post(client, form, "cancel_email").status_code == 303
    assert _post(client, form, "confirm_email", code=code).status_code == 409
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == OLD_EMAIL
    assert _snapshot(archive_path, "SELECT state FROM brawliprout_email_verifications") == [("retired",), ("retired",)]
    assert not registration_mailer.email_notifications


def test_email_codes_cannot_be_used_with_a_different_purpose(settings_client, archive_path, registration_mailer):
    client, clock, _ = settings_client
    _, existing = _account(archive_path, OLD_EMAIL)
    _, legacy = _account(archive_path, name="Camille")
    security = AccountSecurity(archive_path, clock=lambda: clock.now)
    add = security.start_email(legacy, "ajout@example.org", PASSWORD, ip=SERVICE_IP)
    security.deliver(add, lambda email, code: registration_mailer.send_account_email_code(email, code, previous=False))
    _login(client)
    _advance_to_new_address(client, registration_mailer)
    registration = RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    registration.request_code("inscription@example.org", context=accounts.new_token(), ip=SERVICE_IP)
    clock.now += RESEND_SECONDS
    reset = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    reset.deliver(reset.prepare(OLD_EMAIL, context=accounts.new_token(), ip=SERVICE_IP))
    captured = {
        EMAIL_ADD: add.pending.code,
        EMAIL_OLD: registration_mailer.settings_codes[1][1],
        EMAIL_NEW: registration_mailer.settings_codes[2][1],
        email_verification.REGISTRATION: registration_mailer.messages[-1][1],
        email_verification.PASSWORD_RESET: registration_mailer.reset_messages[-1][1],
    }
    with email_verification._transaction(archive_path) as connection:
        rows = connection.execute(
            "SELECT purpose, token_hash, context_hash FROM brawliprout_email_verifications",
        ).fetchall()
        assert {purpose for purpose, _, _ in rows} == set(captured)
        secret = email_verification.load_email_code_secret()
        for purpose, token_hash, context_hash in rows:
            for other in captured.keys() - {purpose}:
                proof, _ = email_verification._verify_code(
                    connection, secret, clock.now, other, token_hash, captured[purpose], context_hash, SERVICE_IP,
                )
                assert proof is None
    assert accounts.read_account(archive_path, existing) is not None


def test_correct_password_is_required_for_both_actions_and_attempts_are_shared(
    settings_client, archive_path, registration_mailer,
):
    client, _, _ = settings_client
    _account(archive_path)
    token = _login(client)
    for action in ("email", "password", "email", "password", "password"):
        response = (
            _start_email(client, password="mot-de-passe-invalide") if action == "email"
            else _password_change(client, current_password="mot-de-passe-invalide")
        )
        assert response.status_code == 403 and "Le mot de passe actuel est incorrect." in response.text
        assert "mot-de-passe-invalide" not in response.text
    blocked = _start_email(client)
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == str(accounts.ATTEMPT_WINDOW_SECONDS)
    assert not registration_mailer.settings_codes
    assert accounts.read_account(archive_path, token) is not None
    assert _enter(_browser(), USER, path="/connexion").status_code == 303


def test_legacy_user_can_change_password_without_email_configuration(settings_client, archive_path, registration_mailer, monkeypatch):
    client, _, _ = settings_client
    account_id, secondary = _account(archive_path)
    token = _login(client)
    monkeypatch.delenv("BRAWL_EMAIL_CODE_SECRET")
    same = _password_change(client, password=PASSWORD)
    assert same.status_code == 400 and "un nouveau mot de passe différent" in same.text
    mismatch = _password_change(client, password_confirmation=PASSWORD)
    assert mismatch.status_code == 400 and "Les mots de passe doivent être identiques" in mismatch.text
    assert all(value not in mismatch.text for value in (PASSWORD, NEW_PASSWORD))
    response = _password_change(client)
    assert response.status_code == 303 and response.headers["location"] == PATH + "?etat=mot-de-passe-modifie"
    new_token = client.cookies[SESSION_COOKIE]
    assert new_token != token
    assert accounts.read_account(archive_path, token) is None and accounts.read_account(archive_path, secondary) is None
    assert accounts.read_account(archive_path, new_token).id == account_id
    assert not registration_mailer.password_notifications
    other = _browser()
    assert _enter(other, USER, path="/connexion").status_code == 401
    assert _login(other, password=NEW_PASSWORD)


def test_renewed_session_keeps_host_secure_cookie_attributes(settings_client, archive_path):
    _account(archive_path)
    browser = _browser(https=True)
    old_token = _login(browser)
    response = _password_change(browser)
    assert response.status_code == 303
    cookies = [cookie for cookie in browser.cookies.jar if cookie.name == "__Host-" + SESSION_COOKIE]
    assert len(cookies) == 1
    cookie = cookies[0]
    assert cookie.value != old_token and accounts.read_account(archive_path, old_token) is None
    assert cookie.secure and cookie.path == "/" and "HttpOnly" in cookie._rest and cookie._rest["SameSite"] == "lax"


def test_email_attempt_quota_spans_both_steps_and_ip_addresses(settings_client, archive_path, registration_mailer, monkeypatch):
    client, _, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    token = _login(client)
    monkeypatch.setattr(email_verification, "EMAIL_CHECK_LIMIT", 2)
    assert _start_email(client).status_code == 303
    old_code = registration_mailer.settings_codes[-1][1]
    old_form = client.get(PATH)
    assert _post(client, old_form, "confirm_email", code=_wrong(old_code)).status_code == 422
    assert _post(client, old_form, "confirm_email", code=old_code).status_code == 303
    assert _post(client, client.get(PATH), "send_email").status_code == 303
    other_ip = _browser()
    other_ip.cookies.set(SESSION_COOKIE, token)
    blocked = _post(other_ip, other_ip.get(PATH), "confirm_email", code=registration_mailer.settings_codes[-1][1])
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    assert not registration_mailer.email_notifications


def test_changing_password_retires_recovery_and_pending_address_change(
    settings_client, archive_path, registration_mailer, caplog,
):
    client, clock, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    token = _login(client)
    reset = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    recovery_context = accounts.new_token()
    pending = reset.prepare(OLD_EMAIL, context=recovery_context, ip=SERVICE_IP)
    reset.deliver(pending)
    clock.now += RESEND_SECONDS
    obsolete_email_code = _advance_to_new_address(client, registration_mailer)
    email_form = client.get(PATH)
    registration_mailer.notification_failure = RuntimeError(f"Information privée {OLD_EMAIL}")
    changed = _password_change(client)
    assert changed.status_code == 303
    assert registration_mailer.password_notifications == [OLD_EMAIL]
    assert OLD_EMAIL not in caplog.text and NEW_PASSWORD not in caplog.text
    assert _post(client, email_form, "confirm_email", code=obsolete_email_code).status_code == 403
    assert reset.confirm(pending.request.token, pending.code, context=recovery_context, ip=SERVICE_IP, password=PASSWORD).email is None
    assert _snapshot(archive_path, "SELECT account_id FROM brawliprout_account_email_changes") == []
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == OLD_EMAIL
    assert accounts.read_account(archive_path, token) is None
    assert accounts.authenticate(archive_path, USER, NEW_PASSWORD)


def test_settings_csrf_is_required_and_pending_email_is_bound_to_its_session(
    settings_client, archive_path, registration_mailer,
):
    client, _, _ = settings_client
    _account(archive_path, OLD_EMAIL)
    _login(client)
    assert _post(
        client, client.get(PATH + "?modifier=email"), "start_email",
        email=NEW_EMAIL, current_password=PASSWORD, csrf_token="invalide",
    ).status_code == 403
    assert _password_change(client, csrf_token="invalide").status_code == 403
    assert not registration_mailer.settings_codes
    assert _start_email(client).status_code == 303
    form = client.get(PATH)
    for action in ("send_email", "confirm_email", "cancel_email"):
        assert _post(client, form, action, change_csrf="invalide").status_code == 403
    another_session = _browser()
    _login(another_session)
    other_form = another_session.get(PATH + "?modifier=email")
    assert "Confirme l’adresse actuelle" not in other_form.text
    assert _post(
        another_session, other_form, "confirm_email", code=registration_mailer.settings_codes[-1][1],
        change_csrf=_page_fields(form)["change_csrf"],
    ).status_code == 409
    assert _start_email(another_session).status_code == 409
    assert len(registration_mailer.settings_codes) == 1


def test_expiring_the_session_prevents_the_final_email_change(settings_client, archive_path, registration_mailer):
    client, clock, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    token = _login(client)
    code = _advance_to_new_address(client, registration_mailer)
    page = client.get(PATH)
    _edit(archive_path, "UPDATE brawliprout_sessions SET expires_at = ? WHERE token_hash = ?", (clock.now, accounts._digest(token)))
    response = _post(client, page, "confirm_email", code=code)
    assert response.status_code == 303 and response.headers["location"] == LOGIN
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == OLD_EMAIL
    assert not registration_mailer.email_notifications


def test_delivery_that_finishes_after_the_address_change_deadline_is_not_accepted(
    settings_client, archive_path, registration_mailer, monkeypatch,
):
    client, clock, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    _login(client)
    assert _start_email(client).status_code == 303
    clock.now += EMAIL_CONTEXT_SECONDS - 1

    def finish_too_late(email, code, *, previous):
        assert email == OLD_EMAIL and previous
        clock.now += 2

    monkeypatch.setattr(registration_mailer, 'send_account_email_code', finish_too_late)
    response = _post(client, client.get(PATH), 'send_email')
    assert response.status_code == 409 and 'Ce code n’est plus actif' in response.text
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == OLD_EMAIL
    assert not registration_mailer.email_notifications


def test_expiring_the_session_during_password_check_prevents_a_late_change(settings_client, archive_path, monkeypatch):
    client, clock, _ = settings_client
    _account(archive_path)
    session = _login(client)
    page = client.get(PATH + "?modifier=mot-de-passe")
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
        pending = pool.submit(
            _post, client, page, "password", current_password=PASSWORD,
            password=NEW_PASSWORD, password_confirmation=NEW_PASSWORD,
        )
        try:
            assert verified.wait(5)
            _edit(archive_path, "UPDATE brawliprout_sessions SET expires_at = ? WHERE token_hash = ?",
                  (clock.now, accounts._digest(session)))
        finally:
            resume.set()
        response = pending.result(timeout=5)
    assert response.status_code == 303 and response.headers["location"] == LOGIN
    assert accounts.authenticate(archive_path, USER, PASSWORD)
    assert accounts.authenticate(archive_path, USER, NEW_PASSWORD) is None


def test_simultaneous_email_confirmations_only_commit_once(settings_client, archive_path, registration_mailer):
    client, _, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    token = _login(client)
    code = _advance_to_new_address(client, registration_mailer)
    page = client.get(PATH)
    duplicate = _browser()
    duplicate.cookies.set(SESSION_COOKIE, token)
    start = Barrier(2, timeout=5)

    def confirm(browser):
        start.wait()
        return _post(browser, page, "confirm_email", code=code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(confirm, (client, duplicate)))
    assert {r.headers["location"] for r in responses} == {PATH + "?etat=email-modifie", LOGIN}
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == NEW_EMAIL
    assert registration_mailer.email_notifications == [OLD_EMAIL, NEW_EMAIL]
    assert len(_snapshot(archive_path, "SELECT token_hash FROM brawliprout_sessions")) == 1


@pytest.mark.parametrize("failure,status", [(RuntimeError("détail confidentiel"), 503), (EmailCodeDeliveryError("débit", retry_after=60), 429)])
def test_resend_failure_keeps_the_address_and_allows_renewal(
    settings_client, archive_path, registration_mailer, caplog, monkeypatch, failure, status,
):
    client, clock, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    _login(client)
    sent_outside_transaction = []
    original_send = registration_mailer.send_account_email_code

    def send(email, code, *, previous):
        with closing(sqlite3.connect(archive_path, timeout=0)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            sent_outside_transaction.append(True)
        original_send(email, code, previous=previous)

    monkeypatch.setattr(registration_mailer, "send_account_email_code", send)
    registration_mailer.settings_failure = failure
    denied = _start_email(client)
    assert denied.status_code == status and sent_outside_transaction == [True]
    assert str(failure) not in denied.text and str(failure) not in caplog.text
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == OLD_EMAIL
    assert "Code inactif" in denied.text
    assert _post(client, denied, "confirm_email", code=registration_mailer.settings_codes[-1][1]).status_code == 422
    clock.now += RESEND_SECONDS
    registration_mailer.settings_failure = None
    assert _post(client, client.get(PATH), "send_email").status_code == 303
    assert len(registration_mailer.settings_codes) == 2 and sent_outside_transaction == [True, True]


def test_email_change_survives_notification_failure_on_both_addresses(settings_client, archive_path, registration_mailer, caplog):
    client, _, _ = settings_client
    account_id, _ = _account(archive_path, OLD_EMAIL)
    _login(client)
    code = _advance_to_new_address(client, registration_mailer)
    registration_mailer.notification_failure = RuntimeError("détail confidentiel")
    assert _post(client, client.get(PATH), "confirm_email", code=code).status_code == 303
    assert _snapshot(archive_path, SELECT_ACCOUNT.format(account_id))[0][0] == NEW_EMAIL
    assert registration_mailer.email_notifications == [OLD_EMAIL, NEW_EMAIL]
    assert all(value not in caplog.text for value in (OLD_EMAIL, NEW_EMAIL, "détail confidentiel"))
