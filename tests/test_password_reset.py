import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier, Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import account_pages, accounts, email_verification, main
from app.account_pages import RESET_CONTEXT_COOKIE, RESET_REQUEST_COOKIE, SESSION_COOKIE
from app.admin_access import is_admin, set_admin
from app.battle_archive import read_archive, save_battles
from app.email_verification import CODE_SECONDS, RESEND_SECONDS, EmailCodeDeliveryError, EmailCodeRateLimited
from app.email_verification import PasswordResetVerification, RegistrationEmailVerification, migrate_email_verification
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from test_account_pages import PASSWORD, _csrf, _enter
from test_registration_pages import _snapshot, _wrong

PATH = "/mot-de-passe-oublie"
LOGIN = "/connexion?mot-de-passe=reinitialise"
GENERIC = "Si un compte est associé à cette adresse, tu recevras un code de récupération."
EMAIL = "Jade@example.com"
NEW_PASSWORD = "autre-phrase-fictive-pour-les-tests"
IP = "192.0.2.1"


@pytest.fixture
def recovery(client_factory, monkeypatch):
    client, _ = client_factory()
    clock = SimpleNamespace(now=1_800_000_000)
    monkeypatch.setattr(account_pages, "time", lambda: clock.now)
    return client, clock


def _browser(ip="192.0.2.2", *, https=False, app=main.app):
    return TestClient(app, base_url="https://testserver" if https else "http://testserver", client=(ip, 50000))


def _edit(archive_path, sql, parameters=()):
    with closing(sqlite3.connect(archive_path)) as connection, connection:
        connection.execute(sql, parameters)


def _verified_user(archive_path, *, email=EMAIL):
    token = accounts.create_account(archive_path, "Jade", PASSWORD)
    account = accounts.read_account(archive_path, token)
    migrate_email_verification(archive_path)
    _edit(archive_path, "UPDATE brawliprout_accounts SET email = ?, email_key = ?, email_verified_at = ? WHERE id = ?",
          (email, email.casefold(), 1_799_999_900, account.id))
    return account.id, token


def _action(client, page, action, **fields):
    form = SimpleNamespace(text=page.text.split("data-registration", 1)[1])
    return client.post(PATH, data={"csrf_token": _csrf(form), "action": action, **fields}, follow_redirects=False)


def _request_code(client, email=EMAIL):
    return _action(client, client.get(PATH), "send", email=email)


def _complete(client, page, code, **fields):
    return _action(client, page, "complete", **{
        "code": code, "password": NEW_PASSWORD, "password_confirmation": NEW_PASSWORD, **fields,
    })


def _copy_challenge(client):
    other = _browser()
    for name in (RESET_CONTEXT_COOKIE, RESET_REQUEST_COOKIE):
        other.cookies.set(name, client.cookies[name])
    return other


def test_reset_password_ends_all_sessions_and_preserves_account_data(
    recovery, archive_path, registration_mailer, battlelog, monkeypatch,
):
    client, _ = recovery
    account_id, session = _verified_user(archive_path)
    set_admin(archive_path, "Jade", enabled=True)
    assert accounts.save_primary_profile(archive_path, session, "#8JADE", "Jade")
    assert accounts.set_favorite(archive_path, session, "#MATHIS", name="Mathis")
    save_prestige_goal(archive_path, "#8JADE", 16000001, "Colt", 3, account_id=account_id)
    save_battles(archive_path, "#8JADE", battlelog["items"][:1])
    second_session = accounts.authenticate(archive_path, "Jade", PASSWORD)
    assert second_session and second_session != session
    other_account = accounts.create_account(archive_path, "Camille", PASSWORD)
    second_browser = _browser()
    second_browser.cookies.set(SESSION_COOKIE, second_session)
    assert second_browser.get("/admin").status_code == 200
    login = client.get("/connexion")
    assert f'href="{PATH}">Mot de passe oublié ?' in login.text
    assert "Retour à la connexion" in client.get(PATH).text
    assert _enter(client, "Jade", path="/connexion").status_code == 303
    browser_session = client.cookies[SESSION_COOKIE]

    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda _: 42)
    monkeypatch.setenv("BRAWL_UMAMI_ENABLED", "1")
    monkeypatch.setenv("BRAWL_UMAMI_WEBSITE_ID", "4341fb32-ff83-4afa-9955-2901b45ffe2e")
    monkeypatch.setenv("BRAWL_UMAMI_DOMAINS", "testserver")
    sent = _request_code(client, "jade@EXAMPLE.COM")
    assert sent.status_code == 303 and sent.headers["location"] == PATH
    assert registration_mailer.reset_messages == [(EMAIL, "000042")]
    assert accounts.read_account(archive_path, session) is not None
    form = client.get(PATH)
    assert GENERIC in form.text and "j••••@example.com" in form.text and "Code envoyé" not in form.text
    assert "Réinitialiser mon mot de passe" in form.text and 'autocomplete="one-time-code"' in form.text
    assert "Pseudo BSTracker" not in form.text and 'id="brawl-analytics"' not in form.text
    assert form.headers["cache-control"] == "no-store" and form.headers["referrer-policy"] == "no-referrer"
    assert all(value not in form.text for value in (EMAIL, "000042", NEW_PASSWORD, client.cookies[RESET_REQUEST_COOKIE]))
    assert b"000042" not in archive_path.read_bytes()

    completed = _complete(client, form, "000042")
    assert completed.status_code == 303 and completed.headers["location"] == LOGIN
    assert all(name not in client.cookies for name in (SESSION_COOKIE, RESET_CONTEXT_COOKIE, RESET_REQUEST_COOKIE))
    assert registration_mailer.notifications == [EMAIL]
    assert "Ton mot de passe a été modifié." in client.get(LOGIN).text
    assert second_browser.get("/admin", follow_redirects=False).status_code == 303
    assert accounts.read_account(archive_path, session) is None
    assert accounts.read_account(archive_path, second_session) is None
    assert accounts.read_account(archive_path, browser_session) is None
    assert accounts.read_account(archive_path, other_account).username == "Camille"
    assert _enter(client, "Jade", path="/connexion").status_code == 401
    login = client.get("/connexion")
    logged_in = client.post(
        "/connexion", data={"username": "Jade", "password": NEW_PASSWORD, "csrf_token": _csrf(login)},
        follow_redirects=False,
    )
    assert logged_in.status_code == 303 and client.get("/admin").status_code == 200
    current_account = accounts.read_account(archive_path, client.cookies[SESSION_COOKIE])
    assert (current_account.id, current_account.primary_tag, current_account.primary_name) == (account_id, "#8JADE", "Jade")
    assert is_admin(archive_path, account_id)
    assert accounts.read_favorites(archive_path, account_id) == [accounts.FavoritePlayer("#MATHIS", "Mathis")]
    assert read_prestige_goals(archive_path, "#8JADE", account_id=account_id)[0].target_prestige == 3
    assert read_archive(archive_path, "#8JADE") == (1, battlelog["items"][:1])


def test_public_responses_are_equivalent_and_account_lookup_runs_after_the_response(
    recovery, archive_path, registration_mailer, monkeypatch,
):
    _verified_user(archive_path)
    accounts.create_account(archive_path, "Historique", PASSWORD)
    _edit(archive_path, "UPDATE brawliprout_accounts SET email = ?, email_key = ? WHERE username = 'Historique'",
          ("jean@example.com", "jean@example.com"))
    response_sent = Event()
    original_bind = PasswordResetVerification._bind_recipient
    checks = []

    def bind_after_response(service, token):
        assert response_sent.is_set()
        checks.append(True)
        return original_bind(service, token)

    async def observe_response(scope, receive, send):
        async def record(message):
            await send(message)
            if (scope.get("path") == PATH and scope.get("method") == "POST"
                    and message["type"] == "http.response.body" and not message.get("more_body")):
                response_sent.set()
        await main.app(scope, receive, record)

    monkeypatch.setattr(PasswordResetVerification, "_bind_recipient", bind_after_response)
    pages = []
    for ip, address in [(IP, "jade@example.com"), ("192.0.2.2", "jo@example.com"), ("192.0.2.3", "jean@example.com")]:
        client = _browser(ip, app=observe_response)
        response_sent.clear()
        response = _request_code(client, address)
        assert response.status_code == 303 and response.headers["location"] == PATH and not response.content
        assert address not in response.headers["location"]
        page = client.get(PATH)
        assert page.status_code == 200 and GENERIC in page.text
        assert "j••••@example.com" in page.text
        pages.append(page.text.replace(_csrf(page), "[csrf]"))
        wrong = _wrong(registration_mailer.reset_messages[0][1])
        assert _complete(client, page, wrong).status_code == 422

    assert pages[0] == pages[1] == pages[2] and len(checks) == 3
    assert [email for email, _ in registration_mailer.reset_messages] == [EMAIL]
    assert not registration_mailer.notifications
    assert _enter(_browser(), "Historique", path="/connexion").status_code == 303


def test_expired_code_is_rejected_after_refresh(recovery, archive_path, registration_mailer):
    client, clock = recovery
    _verified_user(archive_path)
    assert _request_code(client).status_code == 303
    code = registration_mailer.reset_messages[-1][1]
    clock.now += CODE_SECONDS - 1
    assert 'id="registration-remaining">00:01<' in client.get(PATH).text
    clock.now += 1
    expired = client.get(PATH)
    assert "Code expiré" in expired.text and "Renvoyer le code" in expired.text
    assert _complete(client, expired, code).status_code == 410
    assert accounts.authenticate(archive_path, "Jade", PASSWORD)


def test_resending_preserves_deadlines_and_rejects_the_previous_code(
    recovery, archive_path, registration_mailer, monkeypatch,
):
    client, clock = recovery
    _verified_user(archive_path)
    draws = iter((42, 42, 123456))
    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda _: next(draws))
    assert _request_code(client).status_code == 303
    old_browser = _copy_challenge(client)
    clock.now += 30
    refreshed = client.get(PATH)
    assert 'id="registration-remaining">04:30<' in refreshed.text
    assert 'id="registration-wait">00:30<' in refreshed.text
    early = _action(client, refreshed, "resend")
    assert early.status_code == 429 and early.headers["Retry-After"] == "30"
    clock.now += 30
    assert _action(client, refreshed, "resend").status_code == 303
    assert registration_mailer.reset_messages == [(EMAIL, "000042"), (EMAIL, "123456")]
    assert old_browser.cookies[RESET_REQUEST_COOKIE] != client.cookies[RESET_REQUEST_COOKIE]
    assert _complete(old_browser, refreshed, "000042").status_code == 422
    latest = client.get(PATH)
    assert _complete(client, latest, "000042").status_code == 422
    different = _complete(client, latest, "123456", password_confirmation=PASSWORD)
    assert different.status_code == 400
    assert all(value not in different.text for value in (NEW_PASSWORD, PASSWORD, "123456"))
    assert _complete(client, latest, "123456").status_code == 303
    assert _complete(client, client.get(PATH), "123456").status_code == 409
    assert registration_mailer.notifications == [EMAIL]


def test_changing_the_requested_address_cancels_the_original_browser_challenge(
    recovery, archive_path, registration_mailer,
):
    client, _ = recovery
    _verified_user(archive_path)
    assert _request_code(client).status_code == 303
    other = _copy_challenge(client)
    page = client.get(PATH)
    assert _action(client, page, "change").status_code == 303
    assert RESET_REQUEST_COOKIE not in client.cookies
    assert client.cookies[RESET_CONTEXT_COOKIE] != other.cookies[RESET_CONTEXT_COOKIE]
    assert _request_code(client, "other@example.net").status_code == 303
    assert _complete(other, page, registration_mailer.reset_messages[0][1]).status_code == 409
    assert len(registration_mailer.reset_messages) == 1


@pytest.mark.parametrize("switch", ["email", "new_verification", "unverified"])
def test_changing_the_verified_email_invalidates_the_code(recovery, archive_path, registration_mailer, switch):
    client, clock = recovery
    account_id, session = _verified_user(archive_path)
    assert _request_code(client).status_code == 303
    if switch == "email":
        _edit(archive_path, "UPDATE brawliprout_accounts SET email = ?, email_key = ? WHERE id = ?",
              ("jade.other@example.net", "jade.other@example.net", account_id))
    else:
        _edit(archive_path, "UPDATE brawliprout_accounts SET email_verified_at = ? WHERE id = ?",
              (clock.now + 1 if switch == "new_verification" else None, account_id))
    assert _complete(client, client.get(PATH), registration_mailer.reset_messages[0][1]).status_code == 422
    assert accounts.read_account(archive_path, session) is not None and not registration_mailer.notifications


def test_delayed_delivery_ignores_an_address_verified_after_the_request(
    recovery, archive_path, registration_mailer,
):
    _, clock = recovery
    account_id, _ = _verified_user(archive_path)
    service = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    _edit(archive_path, "UPDATE brawliprout_accounts SET email_verified_at = NULL WHERE id = ?", (account_id,))
    context = accounts.new_token()
    pending = service.prepare(EMAIL, context=context, ip=IP)
    clock.now += 1
    _edit(archive_path, "UPDATE brawliprout_accounts SET email_verified_at = ? WHERE id = ?", (clock.now, account_id))
    service.deliver(pending)
    assert not registration_mailer.reset_messages
    assert service.confirm(pending.request.token, pending.code, context=context, ip=IP, password=NEW_PASSWORD).email is None


def test_cookie_and_csrf_protect_every_reset_action(recovery, archive_path, registration_mailer):
    client, _ = recovery
    _verified_user(archive_path)
    secure = _browser(https=True)
    assert _request_code(secure).status_code == 303
    form = secure.get(PATH)
    for name in (RESET_CONTEXT_COOKIE, RESET_REQUEST_COOKIE):
        cookie = next(cookie for cookie in secure.cookies.jar if cookie.name == "__Host-" + name)
        assert cookie.secure and "HttpOnly" in cookie._rest and cookie._rest["SameSite"] == "lax"
    for action in ("send", "resend", "change", "complete"):
        assert secure.post(PATH, data={"action": action, "csrf_token": "invalide"}).status_code == 403
    code = registration_mailer.reset_messages[0][1]
    assert _complete(client, form, code).status_code == 403
    own_form = client.get(PATH)
    client.cookies.set(RESET_REQUEST_COOKIE, secure.cookies["__Host-" + RESET_REQUEST_COOKIE])
    assert _complete(client, own_form, code).status_code == 409
    assert _complete(secure, form, code).status_code == 303
    assert not any(name.removeprefix("__Host-") in {RESET_CONTEXT_COOKIE, RESET_REQUEST_COOKIE}
                   for name in secure.cookies.keys())


def test_registration_and_recovery_codes_are_bound_to_their_purpose(
    recovery, archive_path, registration_mailer, monkeypatch,
):
    client, clock = recovery
    _, session = _verified_user(archive_path)
    service = RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    recovery_service = PasswordResetVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    draws = iter((42, 42, 123))
    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda _: next(draws))
    registration_context = accounts.new_token()
    signup = service.request_code(EMAIL, context=registration_context, ip=IP)
    clock.now += RESEND_SECONDS
    assert _request_code(client).status_code == 303
    assert registration_mailer.messages == [(EMAIL, "000042")]
    assert registration_mailer.reset_messages == [(EMAIL, "000123")]
    assert recovery_service.confirm(
        signup.token, "000042", context=registration_context, ip=IP, password=NEW_PASSWORD,
    ).email is None
    assert service.complete_registration(
        client.cookies[RESET_REQUEST_COOKIE], "000123", context=client.cookies[RESET_CONTEXT_COOKIE],
        ip=IP, username="Camille", password=PASSWORD,
    ) is None
    assert _complete(client, client.get(PATH), "000042").status_code == 422
    assert accounts.read_account(archive_path, session) is not None
    assert _complete(client, client.get(PATH), "000123").status_code == 303


def test_migration_preserves_an_in_progress_registration_from_14_3(
    recovery, archive_path, registration_mailer, monkeypatch,
):
    _, clock = recovery
    service = RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    context = accounts.new_token()
    with monkeypatch.context() as legacy:
        legacy.setattr(email_verification, "_REQUEST_COLUMNS", email_verification._REQUEST_COLUMNS[:2])
        request = service.request_code(EMAIL, context=context, ip=IP, keep_context=True)
    previous = _snapshot(archive_path, "SELECT token_hash, code_mac, expires_at, state FROM brawliprout_email_verifications")
    for _ in range(2):
        migrate_email_verification(archive_path)
    assert _snapshot(archive_path, "SELECT token_hash, code_mac, expires_at, state FROM brawliprout_email_verifications") == previous
    assert _snapshot(archive_path, "SELECT reset_account_id, reset_email_binding FROM brawliprout_email_verifications") == [(None, None)]
    assert service.complete_registration(
        request.token, registration_mailer.messages[0][1], context=context, ip=IP, username="Jade", password=PASSWORD,
    )


def test_registration_and_reset_share_email_cooldown_and_hourly_quotas(
    recovery, archive_path, registration_mailer,
):
    client, clock = recovery
    _verified_user(archive_path)
    registration = RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    context = accounts.new_token()
    registration.request_code(EMAIL, context=context, ip=IP)
    limited = _request_code(client)
    assert limited.status_code == 429 and limited.headers["Retry-After"] == "60"
    for action in ("reset", "registration", "reset", "registration"):
        clock.now += RESEND_SECONDS
        if action == "reset":
            page = client.get(PATH)
            response = _action(client, page, "resend") if RESET_REQUEST_COOKIE in client.cookies else _request_code(client)
            assert response.status_code == 303
        else:
            registration.request_code(EMAIL, context=context, ip=IP)
    clock.now += RESEND_SECONDS
    assert _action(client, client.get(PATH), "resend").status_code == 429
    with pytest.raises(EmailCodeRateLimited) as limit:
        registration.request_code(EMAIL, context=accounts.new_token(), ip="192.0.2.3")
    assert limit.value.retry_after == 3300
    assert len(registration_mailer.messages) + len(registration_mailer.reset_messages) == 5
    assert _enter(_browser(), "Jade", path="/connexion").status_code == 303


def test_registration_and_reset_share_validation_attempts(recovery, archive_path, registration_mailer):
    client, clock = recovery
    _verified_user(archive_path)
    registration = RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    context = accounts.new_token()
    issued = registration.request_code(EMAIL, context=context, ip=IP)
    wrong = _wrong(registration_mailer.messages[-1][1])
    for _ in range(2):
        assert registration.complete_registration(
            issued.token, wrong, context=context, ip=IP, username="Camille", password=NEW_PASSWORD,
        ) is None
    clock.now += RESEND_SECONDS
    assert _request_code(client).status_code == 303
    page = client.get(PATH)
    code = registration_mailer.reset_messages[-1][1]
    for _ in range(3):
        assert _complete(client, page, _wrong(code)).status_code == 422
    assert _complete(client, page, code).status_code == 429
    assert not registration_mailer.notifications
    assert accounts.authenticate(archive_path, "Jade", PASSWORD)


def test_ip_quota_uses_the_asgi_ip_across_both_flows(recovery, archive_path, registration_mailer, monkeypatch):
    client, clock = recovery
    _verified_user(archive_path)
    monkeypatch.setattr(email_verification, "IP_SEND_LIMIT", 1)
    registration = RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now)
    registration.request_code("someone@example.net", context=accounts.new_token(), ip=IP)
    page = client.get(PATH)
    blocked = client.post(
        PATH, data={"action": "send", "email": EMAIL, "csrf_token": _csrf(page)},
        headers={"X-Forwarded-For": "198.51.100.55"}, follow_redirects=False,
    )
    assert blocked.status_code == 429
    assert _request_code(_browser()).status_code == 303 and len(registration_mailer.reset_messages) == 1


@pytest.mark.parametrize("separate_codes", [False, True])
def test_concurrent_resets_can_only_change_the_password_once(
    recovery, archive_path, registration_mailer, separate_codes,
):
    client, clock = recovery
    _verified_user(archive_path)
    assert _request_code(client).status_code == 303
    first_code = registration_mailer.reset_messages[0][1]
    previous_page = client.get(PATH)
    if separate_codes:
        other = _browser()
        clock.now += RESEND_SECONDS
        assert _request_code(other).status_code == 303
    else:
        other = _copy_challenge(client)
    latest = other.get(PATH)
    second_code = registration_mailer.reset_messages[-1][1]
    start = Barrier(2, timeout=5)

    def submit(form):
        start.wait()
        return _complete(*form)

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(response.status_code for response in pool.map(
            submit, [(client, previous_page, first_code), (other, latest, second_code)],
        ))
    assert statuses == [303, 422]
    assert registration_mailer.notifications == [EMAIL]
    assert _snapshot(archive_path, "SELECT state FROM brawliprout_email_verifications") == (
        [("retired",), ("retired",)] if separate_codes else [("retired",)]
    )


def test_login_that_checked_the_old_password_cannot_create_a_late_session(
    recovery, archive_path, registration_mailer, monkeypatch,
):
    client, _ = recovery
    _verified_user(archive_path)
    assert _request_code(client).status_code == 303
    form = client.get(PATH)
    code = registration_mailer.reset_messages[-1][1]
    verified, resume = Event(), Event()
    hasher_class = type(accounts.PASSWORDS)
    verify = hasher_class.verify

    def pause_after_verify(hasher, password_hash, password):
        matches = verify(hasher, password_hash, password)
        if password == PASSWORD:
            verified.set()
            assert resume.wait(5)
        return matches

    monkeypatch.setattr(hasher_class, "verify", pause_after_verify)
    with ThreadPoolExecutor(max_workers=1) as pool:
        old_login = pool.submit(accounts.authenticate, archive_path, "Jade", PASSWORD)
        try:
            assert verified.wait(5)
            assert _complete(client, form, code).status_code == 303
        finally:
            resume.set()
        assert old_login.result(timeout=5) is None
    assert _snapshot(archive_path, "SELECT token_hash FROM brawliprout_sessions") == []
    assert accounts.authenticate(archive_path, "Jade", NEW_PASSWORD)


def test_a_failed_sqlite_change_rolls_back_the_password_and_the_code(
    recovery, archive_path, registration_mailer,
):
    client, _ = recovery
    _, token = _verified_user(archive_path)
    assert _request_code(client).status_code == 303
    code = registration_mailer.reset_messages[-1][1]
    form = client.get(PATH)
    _edit(archive_path, """
        CREATE TRIGGER simulated_failure BEFORE DELETE ON brawliprout_sessions
        BEGIN SELECT RAISE(ABORT, 'Échec simulé'); END
    """)
    assert _complete(client, form, code).status_code == 503
    assert accounts.read_account(archive_path, token) is not None
    assert not registration_mailer.notifications
    _edit(archive_path, "DROP TRIGGER simulated_failure")
    assert accounts.authenticate(archive_path, "Jade", PASSWORD)
    assert _complete(client, form, code).status_code == 303 and registration_mailer.notifications == [EMAIL]


@pytest.mark.parametrize("failure", [RuntimeError("détail confidentiel"), EmailCodeDeliveryError("débit", retry_after=120)])
def test_resend_failure_keeps_the_public_response_generic_and_does_not_change_the_password(
    recovery, archive_path, registration_mailer, caplog, failure,
):
    client, _ = recovery
    _, token = _verified_user(archive_path)
    registration_mailer.reset_failure = failure
    response = _request_code(client)
    assert response.status_code == 303 and response.headers["location"] == PATH and "Retry-After" not in response.headers
    code = registration_mailer.reset_messages[-1][1]
    page = client.get(PATH)
    assert GENERIC in page.text and "Code inactif" not in page.text
    assert _complete(client, page, code).status_code == 422
    assert all(value not in caplog.text for value in (EMAIL, code, NEW_PASSWORD, str(failure)))
    assert accounts.read_account(archive_path, token) is not None
    assert not registration_mailer.notifications


def test_failed_notification_does_not_undo_a_successful_reset(recovery, archive_path, registration_mailer, caplog):
    client, _ = recovery
    _, token = _verified_user(archive_path)
    registration_mailer.notification_failure = RuntimeError(f"Sensible {EMAIL}")
    assert _request_code(client).status_code == 303
    result = _complete(client, client.get(PATH), registration_mailer.reset_messages[-1][1])
    assert result.status_code == 303 and result.headers["location"] == LOGIN
    assert accounts.read_account(archive_path, token) is None
    assert accounts.authenticate(archive_path, "Jade", NEW_PASSWORD)
    assert registration_mailer.notifications == [EMAIL]
    assert EMAIL not in caplog.text and NEW_PASSWORD not in caplog.text


def test_invalid_email_and_missing_config_leave_legacy_login_available(recovery, archive_path, registration_mailer, monkeypatch):
    client, _ = recovery
    accounts.create_account(archive_path, "Historique", PASSWORD)
    invalid = _request_code(client, "adresse-invalide")
    assert invalid.status_code == 400
    assert "Adresse email invalide" in invalid.text
    monkeypatch.delenv("BRAWL_EMAIL_CODE_SECRET")
    form = client.get(PATH)
    assert form.status_code == 200 and "La récupération par email est momentanément indisponible." in form.text
    assert re.search(r'data-send-code[^>]* disabled>', form.text)
    assert _action(client, form, "send", email=EMAIL).status_code == 503
    assert not registration_mailer.reset_messages
    assert _enter(client, "Historique", path="/connexion").status_code == 303
