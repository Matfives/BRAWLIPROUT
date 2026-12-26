import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier, Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import account_pages, accounts, email_verification, main
from app.account_pages import CHALLENGE_COOKIE, REGISTRATION_COOKIE, SESSION_COOKIE
from app.admin_access import set_admin
from app.email_verification import CODE_SECONDS, RESEND_SECONDS, EmailCodeDeliveryError, RegistrationEmailVerification
from app.resend_email import ResendEmailSender
from test_account_pages import PASSWORD, _csrf, _enter

PATH = "/inscription"
EMAIL = "jade.signup@example.com"


@pytest.fixture
def signup(client_factory, monkeypatch):
    client, _ = client_factory()
    clock = SimpleNamespace(now=1_800_000_000)
    monkeypatch.setattr(account_pages, "time", lambda: clock.now)
    return client, clock


def _action(client, page, action, **fields):
    return client.post(
        PATH, data={"action": action, "age_15": "yes", "csrf_token": _csrf(page), **fields}, follow_redirects=False,
    )


def _send(client, email=EMAIL, tag=None):
    params = {"joueur": tag} if tag else {}
    page = client.get(PATH, params=params)
    return _action(client, page, "send", email=email, **params)


def _complete(client, page, code, **fields):
    return _action(client, page, "complete", **{
        "username": "Jade", "password": PASSWORD, "password_confirmation": PASSWORD, "code": code, **fields,
    })


def _snapshot(path, query, parameters=()):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        return connection.execute(query, parameters).fetchall()


def _other_browser(client, *, include_challenge=True):
    browser = TestClient(main.app, client=("192.0.2.2", 50000))
    for name in (REGISTRATION_COOKIE, CHALLENGE_COOKIE) if include_challenge else (REGISTRATION_COOKIE,):
        browser.cookies.set(name, client.cookies[name])
    return browser


def _wrong(code):
    return "000000" if code != "000000" else "111111"


def test_signup_uses_leading_zeros_then_creates_one_verified_account(
    signup, registration_mailer, archive_path, monkeypatch,
):
    client, clock = signup
    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda _: 42)
    monkeypatch.setenv("BRAWL_UMAMI_ENABLED", "1")
    monkeypatch.setenv("BRAWL_UMAMI_WEBSITE_ID", "4341fb32-ff83-4afa-9955-2901b45ffe2e")
    monkeypatch.setenv("BRAWL_UMAMI_DOMAINS", "testserver")
    before = client.get(PATH)
    assert 'id="brawl-analytics"' in client.get("/").text
    assert "Créer mon compte" in before.text and "Recevoir mon code" in before.text
    assert 'id="brawl-analytics"' not in before.text
    assert before.headers["cache-control"] == "no-store"
    assert before.headers["referrer-policy"] == "no-referrer"
    sent = _send(client)
    assert sent.status_code == 303 and sent.headers["location"] == PATH
    assert registration_mailer.messages == [(EMAIL, "000042")]
    assert client.cookies[REGISTRATION_COOKIE] != client.cookies[CHALLENGE_COOKIE]
    assert SESSION_COOKIE not in client.cookies
    assert _snapshot(archive_path, "SELECT id FROM brawliprout_accounts") == []
    assert _snapshot(archive_path, "SELECT token_hash FROM brawliprout_sessions") == []

    page = client.get(PATH)
    assert "Vérifie ton adresse email" in page.text and "j••••@example.com" in page.text
    assert 'autocomplete="one-time-code"' in page.text and 'inputmode="numeric"' in page.text
    for secret in (EMAIL, "000042", PASSWORD, client.cookies[CHALLENGE_COOKIE], client.cookies[REGISTRATION_COOKIE]):
        assert secret not in page.text
    completed = _complete(client, page, "000042")
    assert completed.status_code == 303 and completed.headers["location"] == "/tableau-de-bord"
    assert SESSION_COOKIE in client.cookies
    assert REGISTRATION_COOKIE not in client.cookies and CHALLENGE_COOKIE not in client.cookies
    (email, key, verified_at, password_hash), = _snapshot(
        archive_path, "SELECT email, email_key, email_verified_at, password_hash FROM brawliprout_accounts",
    )
    assert (email, key, verified_at) == (EMAIL, EMAIL.casefold(), clock.now)
    assert password_hash.startswith("$argon2id$") and accounts.PASSWORDS.verify(password_hash, PASSWORD)
    assert client.get("/tableau-de-bord").status_code == 200


def test_invalid_email_is_rejected_without_sending_or_opening_the_archive(signup, registration_mailer, archive_path):
    client, _ = signup
    response = _send(client, "adresse-invalide")
    assert response.status_code == 400
    assert "Adresse email invalide" in response.text
    assert not registration_mailer.messages and not archive_path.exists()


def test_wrong_code_and_attempt_limit_are_enforced_by_the_server(signup, registration_mailer, archive_path):
    client, clock = signup
    assert _send(client).status_code == 303
    code = registration_mailer.messages[-1][1]
    page = client.get(PATH)
    for _ in range(email_verification.EMAIL_CHECK_LIMIT):
        rejected = _complete(client, page, _wrong(code))
        assert rejected.status_code == 422 and "Le code est incorrect" in rejected.text
    clock.now += RESEND_SECONDS
    assert _action(client, page, "resend").status_code == 303
    locked = _complete(client, client.get(PATH), registration_mailer.messages[-1][1])
    assert locked.status_code == 429 and "Trop de tentatives de vérification" in locked.text
    assert int(locked.headers["retry-after"]) == email_verification.WINDOW_SECONDS - RESEND_SECONDS
    assert SESSION_COOKIE not in client.cookies
    assert _snapshot(archive_path, "SELECT id FROM brawliprout_accounts") == []


def test_refresh_preserves_server_deadlines_and_rejects_an_early_resend(signup, registration_mailer):
    client, clock = signup
    assert _send(client).status_code == 303
    key = client.cookies[CHALLENGE_COOKIE]
    started = client.get(PATH)
    assert 'id="registration-remaining">05:00<' in started.text
    assert 'id="registration-wait">01:00<' in started.text
    clock.now += 30
    refreshed = client.get(PATH)
    assert 'id="registration-remaining">04:30<' in refreshed.text
    assert 'id="registration-wait">00:30<' in refreshed.text
    assert client.cookies[CHALLENGE_COOKIE] == key
    early = _action(client, refreshed, "resend")
    assert early.status_code == 429 and early.headers["retry-after"] == "30"
    assert len(registration_mailer.messages) == 1


@pytest.mark.parametrize("wait", [RESEND_SECONDS, CODE_SECONDS])
def test_resent_code_replaces_the_old_one_even_after_expiration(signup, registration_mailer, archive_path, monkeypatch, wait):
    client, clock = signup
    draws = iter((42, 42, 123))
    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda _: next(draws))
    assert _send(client).status_code == 303
    original = client.get(PATH)
    old_browser = _other_browser(client)
    clock.now += wait
    if wait == CODE_SECONDS:
        RegistrationEmailVerification(archive_path, registration_mailer, clock=lambda: clock.now).cleanup_expired()
        expired = client.get(PATH)
        assert "Code expiré" in expired.text and "Renvoyer le code" in expired.text
        assert _complete(client, expired, "000042").status_code == 410
    assert _action(client, original, "resend").status_code == 303
    assert registration_mailer.messages == [(EMAIL, "000042"), (EMAIL, "000123")]
    assert client.cookies[CHALLENGE_COOKIE] != old_browser.cookies[CHALLENGE_COOKIE]
    assert _complete(old_browser, original, "000042").status_code in {410, 422}
    latest = client.get(PATH)
    assert _complete(client, latest, "000042").status_code == 422
    assert _complete(client, latest, "000123").status_code == 303


def test_old_cookies_and_code_cannot_be_replayed(signup, registration_mailer, archive_path):
    client, _ = signup
    assert _send(client).status_code == 303
    original = client.get(PATH)
    code = registration_mailer.messages[-1][1]
    other = _other_browser(client)
    assert _complete(client, original, code).status_code == 303
    assert _complete(other, original, code, username="Camille").status_code == 409
    assert SESSION_COOKIE not in other.cookies
    assert _snapshot(archive_path, "SELECT username FROM brawliprout_accounts") == [("Jade",)]
    assert len(_snapshot(archive_path, "SELECT token_hash FROM brawliprout_sessions")) == 1


def test_changing_email_cancels_the_original_request_and_keeps_the_public_profile(signup, registration_mailer):
    client, _ = signup
    assert _send(client, tag="8jade").status_code == 303
    original = client.get(PATH)
    abandoned = _other_browser(client)
    code = registration_mailer.messages[-1][1]
    change = _action(client, original, "change")
    assert change.status_code == 303 and change.headers["location"] == "/inscription?joueur=8JADE"
    assert CHALLENGE_COOKIE not in client.cookies
    assert abandoned.cookies[REGISTRATION_COOKIE] != client.cookies[REGISTRATION_COOKIE]
    assert _complete(abandoned, original, code).status_code == 409
    form = client.get(change.headers["location"])
    assert "Adresse email" in form.text and "j••••@example.com" not in form.text
    sent = _action(client, form, "send", email="jade.other@example.net", joueur="8JADE")
    assert sent.status_code == 303 and sent.headers["location"] == PATH
    assert registration_mailer.messages[-1][0] == "jade.other@example.net"
    completed = _complete(client, client.get(PATH), registration_mailer.messages[-1][1])
    assert completed.status_code == 303 and completed.headers["location"] == "/joueurs/8JADE"


def test_tracking_signup_keeps_the_tag_through_resend_until_explicit_activation(
    signup, registration_mailer, archive_path, monkeypatch,
):
    client, clock = signup
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    profile = client.get("/joueurs", params={"tag": " #2abc123 "})
    assert profile.text.index('class="profile-card"') < profile.text.index("Active ton suivi automatique")
    assert profile.text.index("Active ton suivi automatique") < profile.text.index("Ses brawlers")
    assert 'href="/connexion?joueur=2ABC123">Se connecter pour activer le suivi</a>' in profile.text
    assert 'href="/connexion?joueur=2ABC123">Se connecter</a>' in profile.text
    assert 'href="/inscription?joueur=2ABC123">Créer un compte gratuit</a>' in profile.text
    assert "/profil-principal" not in profile.text

    start = client.get("/inscription?joueur=2ABC123")
    assert 'name="joueur" value="2ABC123"' in start.text
    sent = _action(client, start, "send", email=EMAIL, joueur="2ABC123")
    verification = client.get(sent.headers["location"])
    assert "Vérifie ton adresse email" in verification.text and "#2ABC123" in verification.text
    assert 'href="/connexion?joueur=2ABC123"' in verification.text
    clock.now += RESEND_SECONDS
    assert _action(client, verification, "resend", joueur="8JADE").status_code == 303
    renewed = client.get(PATH + "?joueur=8JADE")
    assert "#2ABC123" in renewed.text and "#8JADE" not in renewed.text
    finish = _complete(client, renewed, registration_mailer.messages[-1][1])
    assert finish.status_code == 303 and finish.headers["location"] == "/joueurs/2ABC123"

    returned = client.get(finish.headers["location"])
    assert "Activer le suivi automatique</button>" in returned.text
    assert accounts.read_primary_tags(archive_path) == set()
    active = client.post("/joueurs/2ABC123/profil-principal", data={"csrf_token": _csrf(returned)})
    assert "Suivi automatique activé" in active.text and "même quand tu es déconnecté" in active.text
    assert "/profil-principal" not in active.text
    assert accounts.read_primary_tags(archive_path) == {"#2ABC123"}


def test_name_collision_is_reported_only_after_code_proof(signup, registration_mailer, archive_path):
    client, _ = signup
    accounts.create_account(archive_path, "Jade", PASSWORD)
    assert _send(client).status_code == 303
    page = client.get(PATH)
    code = registration_mailer.messages[-1][1]
    assert _complete(client, page, _wrong(code), username="jade").status_code == 422
    collision = _complete(client, page, code, username="jade")
    assert collision.status_code == 409 and "Ce pseudo est déjà utilisé" in collision.text
    assert _complete(client, page, code, username="Jade_2").status_code == 303


def test_existing_email_uses_the_same_send_path_and_a_generic_failure(signup, registration_mailer, archive_path):
    client, clock = signup
    assert _send(client).status_code == 303
    assert _complete(client, client.get(PATH), registration_mailer.messages[-1][1]).status_code == 303
    clock.now += RESEND_SECONDS
    other = TestClient(main.app, client=("192.0.2.2", 50000))
    sent = _send(other, EMAIL.upper())
    assert sent.status_code == 303 and sent.headers["location"] == PATH
    assert len(registration_mailer.messages) == 2
    page = other.get(PATH)
    code = registration_mailer.messages[-1][1]
    assert _complete(other, page, _wrong(code), username="Camille").status_code == 422
    rejected = _complete(other, page, code, username="Camille")
    assert rejected.status_code == 409 and "Cette inscription n’a pas pu aboutir" in rejected.text
    assert "adresse est déjà utilisée" not in rejected.text and SESSION_COOKIE not in other.cookies
    assert _snapshot(archive_path, "SELECT username FROM brawliprout_accounts") == [("Jade",)]


def test_password_confirmation_is_checked_without_returning_the_passwords(signup, registration_mailer):
    client, _ = signup
    assert _send(client).status_code == 303
    page = client.get(PATH)
    code = registration_mailer.messages[-1][1]
    rejected = _complete(client, page, code, password_confirmation="autre-mot-de-passe-de-test")
    assert rejected.status_code == 400 and "Les mots de passe doivent être identiques" in rejected.text
    assert all(value not in rejected.text for value in (PASSWORD, code, "autre-mot-de-passe-de-test"))
    assert _complete(client, page, code).status_code == 303


def test_all_actions_require_csrf_and_the_challenge_must_match_the_browser(signup, registration_mailer, archive_path):
    client, _ = signup
    assert _send(client).status_code == 303
    page = client.get(PATH)
    for action in ("send", "resend", "change", "complete"):
        denied = client.post(PATH, data={"action": action, "age_15": "yes", "csrf_token": "incorrect"}, follow_redirects=False)
        assert denied.status_code == 403
    code = registration_mailer.messages[-1][1]
    guest = TestClient(main.app, client=("192.0.2.2", 50000))
    assert _complete(guest, page, code).status_code == 403
    without_challenge = _other_browser(client, include_challenge=False)
    assert _complete(without_challenge, page, code).status_code == 409
    guest_page = guest.get(PATH)
    guest.cookies.set(CHALLENGE_COOKIE, client.cookies[CHALLENGE_COOKIE])
    assert _complete(guest, guest_page, code).status_code == 409
    assert len(registration_mailer.messages) == 1
    assert _snapshot(archive_path, "SELECT id FROM brawliprout_accounts") == []


def test_duplicate_completions_in_parallel_create_only_one_account_and_session(signup, registration_mailer, archive_path):
    client, _ = signup
    assert _send(client).status_code == 303
    page = client.get(PATH)
    code = registration_mailer.messages[-1][1]
    browsers = (client, _other_browser(client))
    start = Barrier(2, timeout=5)

    def submit(browser):
        start.wait()
        return _complete(browser, page, code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, browsers))
    assert sum(response.status_code == 303 for response in responses) == 1
    assert all(response.status_code in {303, 409, 422} for response in responses)
    assert _snapshot(archive_path, "SELECT username FROM brawliprout_accounts") == [("Jade",)]
    assert len(_snapshot(archive_path, "SELECT token_hash FROM brawliprout_sessions")) == 1


def test_while_sending_a_second_post_is_blocked_and_other_pages_load(
    signup, registration_mailer, monkeypatch,
):
    client, _ = signup
    page = client.get(PATH)
    other = _other_browser(client, include_challenge=False)
    sending, release = Event(), Event()
    send = registration_mailer.send_code

    def slow_send(address, code):
        sending.set()
        assert release.wait(5)
        send(address, code)

    monkeypatch.setattr(registration_mailer, "send_code", slow_send)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(_action, client, page, "send", email=EMAIL)
        try:
            assert sending.wait(5)
            assert other.get("/").status_code == 200
            duplicate = _action(other, page, "send", email=EMAIL)
            assert duplicate.status_code == 429
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 303
    assert len(registration_mailer.messages) == 1


def test_send_quota_uses_the_asgi_client_ip(signup, registration_mailer, monkeypatch):
    client, _ = signup
    monkeypatch.setattr(email_verification, "IP_SEND_LIMIT", 1)
    assert _send(client).status_code == 303
    same_ip = TestClient(main.app, client=("192.0.2.1", 50000))
    page = same_ip.get(PATH)
    rejected = same_ip.post(
        PATH, data={"action": "send", "age_15": "yes", "email": "camille@example.net", "csrf_token": _csrf(page)},
        headers={"X-Forwarded-For": "198.51.100.5"}, follow_redirects=False,
    )
    assert rejected.status_code == 429
    other_ip = TestClient(main.app, client=("192.0.2.2", 50000))
    assert _send(other_ip, "camille@example.net").status_code == 303
    assert len(registration_mailer.messages) == 2


def test_delivery_failure_does_not_issue_a_challenge_or_leak_details(
    signup, registration_mailer, archive_path, caplog,
):
    client, _ = signup
    registration_mailer.failure = RuntimeError("détail confidentiel du fournisseur")
    response = _send(client)
    assert response.status_code == 503
    assert "L’envoi du code a échoué" in response.text
    code = registration_mailer.messages[-1][1]
    for value in (EMAIL, code, "détail confidentiel du fournisseur"):
        assert value not in response.text and value not in caplog.text
    assert CHALLENGE_COOKIE not in client.cookies and SESSION_COOKIE not in client.cookies
    assert _snapshot(archive_path, "SELECT id FROM brawliprout_accounts") == []


def test_provider_429_is_respected_on_refresh_and_in_other_browsers(signup, registration_mailer):
    client, clock = signup
    registration_mailer.failure = EmailCodeDeliveryError("débit fournisseur", retry_after=130)
    response = _send(client)
    assert response.status_code == 429 and response.headers["retry-after"] == "130"
    assert "L’envoi est momentanément limité" in response.text
    registration_mailer.failure = None
    clock.now += 30
    refresh = client.get(PATH)
    assert 'id="registration-wait">01:40<' in refresh.text
    other = TestClient(main.app, client=("192.0.2.2", 50000))
    early = _send(other, "camille@example.net")
    assert early.status_code == 429 and early.headers["retry-after"] == "100"
    assert len(registration_mailer.messages) == 1
    clock.now += 100
    assert _send(other, "camille@example.net").status_code == 303
    assert len(registration_mailer.messages) == 2


@pytest.mark.parametrize("missing", ["hmac", "provider"])
def test_missing_email_config_keeps_legacy_login_and_admin_access(signup, archive_path, monkeypatch, missing):
    client, _ = signup
    old_session = accounts.create_account(archive_path, "Ancien", PASSWORD)
    set_admin(archive_path, "Ancien", enabled=True)
    if missing == "hmac":
        monkeypatch.delenv("BRAWL_EMAIL_CODE_SECRET")
    else:
        monkeypatch.setattr(account_pages, "ResendEmailSender", ResendEmailSender)
    page = client.get(PATH)
    assert page.status_code == 200 and "L’inscription par email est momentanément indisponible" in page.text
    assert re.search(r'data-send-code[^>]* disabled>', page.text)
    assert _action(client, page, "send", email=EMAIL).status_code == 503
    assert client.get("/").status_code == 200
    assert _enter(client, "Ancien", path="/connexion").status_code == 303
    assert client.get("/admin").status_code == 200
    assert accounts.read_account(archive_path, old_session).username == "Ancien"


def test_old_form_and_a_direct_completion_cannot_create_accounts(signup, registration_mailer, archive_path):
    client, _ = signup
    page = client.get(PATH)
    legacy = client.post(PATH, data={"username": "Jade", "password": PASSWORD, "csrf_token": _csrf(page)})
    assert legacy.status_code == 400
    assert _complete(client, page, "000042").status_code == 409
    assert not archive_path.exists() and not registration_mailer.messages
    assert SESSION_COOKIE not in client.cookies
