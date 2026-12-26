import json
import logging
import re
import secrets
import sqlite3
from contextlib import closing

import httpx
import pytest

from app import accounts, brand, resend_email
from app.config import ConfigurationError
from app.email_verification import (
    EmailCodeDeliveryError,
    EmailCodeRateLimited,
    EmailVerificationError,
    RegistrationEmailVerification,
)
from app.resend_email import RESEND_URL, ResendDeliveryError, ResendEmailSender

RECIPIENT = "Jade@example.com"
SENDER = "Brawliprout <noreply@mail.brawliprout.fr>"
API_KEY = "re_fixture_1234"
CODE = "004271"
ACK = {"id": "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"}


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.delenv("BRAWL_HOSTNAME", raising=False)
    monkeypatch.setattr(resend_email, "site_brand", brand.load_brand())
    monkeypatch.setenv("BRAWL_EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", API_KEY)
    monkeypatch.setenv("BRAWL_EMAIL_FROM", SENDER)


def _sender(handler):
    return ResendEmailSender(transport=httpx.MockTransport(handler))


def test_sends_one_recipient_and_both_message_formats_with_leading_zeros(configured, caplog):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json=ACK)

    with caplog.at_level(logging.DEBUG):
        _sender(handle).send_code(" Jade@EXAMPLE.Com ", CODE)
    [request] = requests
    assert request.method == "POST" and str(request.url) == RESEND_URL
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    assert request.headers["content-type"] == "application/json"
    assert request.headers["idempotency-key"].startswith("verification/")
    assert request.extensions["timeout"] == {"connect": 3.0, "read": 8.0, "write": 8.0, "pool": 8.0}
    payload = json.loads(request.content)
    assert set(payload) == {"from", "to", "subject", "html", "text"}
    assert payload["from"] == "BSTracker <noreply@mail.brawliprout.fr>" and payload["to"] == [RECIPIENT]
    assert payload["subject"] == "Ton code de vérification BSTracker"
    assert f">{CODE}</strong>" in payload["html"] and f"\n{CODE}\n" in payload["text"]
    assert "5 minutes" in payload["html"] and "indépendant de Supercell" in payload["text"]
    assert "<script" not in payload["html"] and "Message de test" not in payload["html"] + payload["text"]
    assert re.findall(r'href="([^"]+)"', payload["html"]) == ["https://brawliprout.fr"]
    for value in (API_KEY, CODE, RECIPIENT):
        assert value not in caplog.text


def test_new_site_keeps_verified_sender_and_codes(configured, monkeypatch):
    monkeypatch.setenv("BRAWL_HOSTNAME", "bstracker.fr")
    monkeypatch.setattr(resend_email, "site_brand", brand.load_brand())
    messages = []

    def handle(request):
        messages.append(json.loads(request.content))
        return httpx.Response(200, json=ACK)

    sender = _sender(handle)
    sender.send_code(RECIPIENT, CODE)
    sender.send_password_reset_code(RECIPIENT, CODE)
    assert len(messages) == 2
    for message in messages:
        assert message["from"] == "BSTracker <noreply@mail.brawliprout.fr>"
        assert re.findall(r'href="([^"]+)"', message["html"]) == ["https://bstracker.fr"]
        assert "https://bstracker.fr" in message["text"]
        assert all(CODE in message[key] and "Brawliprout" not in message[key] for key in ("html", "text"))


def test_sends_the_recovery_code_and_password_change_notification(configured, caplog):
    payloads = []

    def handle(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json=ACK)

    sender = _sender(handle)
    with caplog.at_level(logging.DEBUG):
        sender.send_password_reset_code(RECIPIENT, CODE)
        sender.send_password_changed(RECIPIENT)
    code_mail, notification = payloads
    assert code_mail["to"] == notification["to"] == [RECIPIENT]
    assert code_mail["subject"] == "Réinitialise ton mot de passe BSTracker"
    assert f">{CODE}</strong>" in code_mail["html"] and f"\n{CODE}\n" in code_mail["text"]
    for template in ("html", "text"):
        assert "5 minutes" in code_mail[template] and "Ton mot de passe reste inchangé" in code_mail[template]
        assert "ne communique jamais ce code" in code_mail[template]
        assert CODE not in notification[template]
        assert "modifié" in notification[template] and "sessions" in notification[template]
    assert notification["subject"] == "Ton mot de passe BSTracker a été modifié"
    assert all(value not in caplog.text for value in (API_KEY, CODE, RECIPIENT))


def test_sends_account_security_emails_in_html_and_text(configured, caplog):
    payloads = []

    def handle(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json=ACK)

    sender = _sender(handle)
    with caplog.at_level(logging.DEBUG):
        sender.send_account_email_code(RECIPIENT, CODE, previous=True)
        sender.send_account_email_code(RECIPIENT, CODE, previous=False)
        sender.send_email_changed(RECIPIENT)
        sender.send_password_changed(RECIPIENT, keep_current_session=True)
    old, new, changed, password = payloads
    assert all(message["to"] == [RECIPIENT] for message in payloads)
    assert "Confirme le changement" in old["subject"] and "Vérifie ta nouvelle adresse" in new["subject"]
    for template in ("html", "text"):
        assert "adresse actuelle" in old[template] and CODE in old[template]
        assert "vérifier cette adresse" in new[template] and CODE in new[template]
        assert "adresse email" in changed[template] and CODE not in changed[template]
        assert "session actuelle a été renouvelée" in password[template] and CODE not in password[template]
    assert all(value not in caplog.text for value in (API_KEY, CODE, RECIPIENT))


def test_sends_account_deletion_code_and_confirmation_in_html_and_text(configured, caplog):
    payloads = []

    def handle(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json=ACK)

    sender = _sender(handle)
    with caplog.at_level(logging.DEBUG):
        sender.send_account_deletion_code(RECIPIENT, CODE)
        sender.send_account_deleted(RECIPIENT)
    code_mail, notification = payloads
    assert code_mail["to"] == notification["to"] == [RECIPIENT]
    assert "suppression" in code_mail["subject"] and "supprimé" in notification["subject"]
    assert f">{CODE}</strong>" in code_mail["html"] and f"\n{CODE}\n" in code_mail["text"]
    for template in ("html", "text"):
        assert "5 minutes" in code_mail[template]
        assert "sessions ont été fermées" in notification[template] and CODE not in notification[template]
    assert all(value not in caplog.text for value in (API_KEY, CODE, RECIPIENT))


@pytest.mark.parametrize(("name", "value"), [
    ("RESEND_API_KEY", None),
    ("RESEND_API_KEY", "cle-invalide"),
    ("RESEND_API_KEY", "re_test\r\nAuthorization: secret"),
    ("BRAWL_EMAIL_FROM", None),
    ("BRAWL_EMAIL_FROM", "Emetteur <test@example.net>, Autre <other@example.net>"),
    ("BRAWL_EMAIL_FROM", "Emetteur <test@example.net>\r\nBcc: other@example.net"),
    ("BRAWL_EMAIL_PROVIDER", None),
    ("BRAWL_EMAIL_PROVIDER", "mock"),
])
def test_invalid_or_missing_settings_prevent_requests(configured, monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=name) as error:
        _sender(lambda _: pytest.fail("Aucune requête attendue."))
    assert not value or value not in str(error.value)


def test_resend_and_code_secrets_must_be_distinct(configured, monkeypatch):
    monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", API_KEY)
    with pytest.raises(ConfigurationError, match="distinctes") as error:
        _sender(lambda _: pytest.fail("Aucune requête attendue."))
    assert API_KEY not in str(error.value)


def test_application_starts_without_email_config(client_factory, monkeypatch):
    monkeypatch.delenv("BRAWL_EMAIL_CODE_SECRET")
    client, _ = client_factory()
    with client:
        assert client.get("/").status_code == 200
        registration = client.get("/inscription")
        assert registration.status_code == 200
        assert "L’inscription par email est momentanément indisponible" in registration.text


@pytest.mark.parametrize(("email", "code"), [
    ("autre@example.net, jade@example.com", CODE),
    ("jade@example.com\r\nBcc: autre@example.net", CODE),
    (RECIPIENT, "<b>012345</b>"),
    (RECIPIENT, "００４２７１"),
])
def test_validates_code_and_single_recipient_before_sending(configured, email, code):
    with pytest.raises(EmailVerificationError):
        _sender(lambda _: pytest.fail("Aucune requête attendue.")).send_code(email, code)


@pytest.mark.parametrize("status", [401, 403, 422, 429, 500])
def test_http_errors_are_controlled_and_headers_and_body_stay_private(configured, caplog, status):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(
            status, headers={"Retry-After": "42"},
            json={"message": f"{API_KEY} {RECIPIENT} {CODE}"},
        )

    with caplog.at_level(logging.DEBUG), pytest.raises(ResendDeliveryError) as error:
        _sender(handle).send_code(RECIPIENT, CODE)
    assert error.value.status_code == status
    assert error.value.retry_after == (42 if status == 429 else None)
    assert len(requests) == (2 if status == 500 else 1)
    for value in (API_KEY, RECIPIENT, CODE):
        assert value not in str(error.value) + caplog.text


@pytest.mark.parametrize("make_error", [httpx.ReadTimeout, httpx.ConnectError])
def test_network_and_timeout_errors_are_bounded_and_do_not_leak(configured, caplog, make_error):
    requests = []

    def handle(request):
        requests.append(request)
        raise make_error(f"{API_KEY} {RECIPIENT} {CODE}", request=request)

    with caplog.at_level(logging.DEBUG), pytest.raises(ResendDeliveryError, match="joindre Resend") as error:
        _sender(handle).send_code(RECIPIENT, CODE)
    assert len(requests) == 2 and error.value.__context__ is None
    for value in (API_KEY, RECIPIENT, CODE):
        assert value not in str(error.value) + caplog.text


@pytest.mark.parametrize("body", [b"<html>erreur</html>", b"[]", b'{"ok":true}', b'{"id":null}', b'{"id":"  "}'])
def test_invalid_receipts_do_not_confirm_delivery(configured, body):
    sender = _sender(lambda _: httpx.Response(200, content=body))
    with pytest.raises(ResendDeliveryError, match="réponse d’envoi invalide"):
        sender.send_code(RECIPIENT, CODE)


@pytest.mark.parametrize("failure", ["timeout", "server"])
def test_retry_reuses_key_and_exact_payload_but_a_new_send_has_its_own_key(configured, failure):
    requests = []

    def handle(request):
        requests.append(request)
        if len(requests) == 1:
            if failure == "timeout":
                raise httpx.ReadTimeout("Délai fictif", request=request)
            return httpx.Response(500)
        return httpx.Response(200, json=ACK)

    sender = _sender(handle)
    sender.send_code(RECIPIENT, CODE)
    sender.send_code(RECIPIENT, CODE)
    first, retry, new = requests
    assert first.content == retry.content == new.content
    assert first.headers["idempotency-key"] == retry.headers["idempotency-key"]
    assert new.headers["idempotency-key"] != first.headers["idempotency-key"]


def test_failed_resend_delivery_revokes_code_and_http_calls_hold_no_sqlite_write_lock(
    configured, archive_path, monkeypatch,
):
    monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", secrets.token_hex(32))
    clock = 1_800_000_000
    context = accounts.new_token()
    failed_token = accounts.new_token()
    requests = []

    def handle(request):
        with closing(sqlite3.connect(archive_path, timeout=0)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            assert db.execute("SELECT COUNT(*) FROM brawliprout_email_verifications WHERE state = 'pending'").fetchone() == (1,)
        requests.append(request)
        return httpx.Response(422) if len(requests) == 1 else httpx.Response(200, json=ACK)

    service = RegistrationEmailVerification(archive_path, _sender(handle), clock=lambda: clock)
    with monkeypatch.context() as issue:
        issue.setattr(accounts, "new_token", lambda: failed_token)
        with pytest.raises(EmailCodeDeliveryError, match="Envoi du code indisponible"):
            service.request_code(RECIPIENT, context=context, ip="192.0.2.1")
    [failed_request] = requests
    failed_code = json.loads(failed_request.content)["text"].split("\n\n")[2]
    credentials = {"context": context, "ip": "192.0.2.1", "username": "Jade", "password": "phrase-test-uniquement"}
    assert service.complete_registration(failed_token, failed_code, **credentials) is None
    with closing(sqlite3.connect(archive_path)) as db:
        assert db.execute("SELECT state FROM brawliprout_email_verifications").fetchall() == [("retired",)]
        assert db.execute("SELECT COUNT(*) FROM brawliprout_accounts").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM brawliprout_sessions").fetchone() == (0,)
    with pytest.raises(EmailCodeRateLimited):
        service.request_code(RECIPIENT, context=context, ip="192.0.2.1")

    clock += 60
    current = service.request_code(RECIPIENT, context=context, ip="192.0.2.1")
    _, sent = requests
    assert sent.headers["idempotency-key"] != failed_request.headers["idempotency-key"]
    valid_code = json.loads(sent.content)["text"].split("\n\n")[2]
    assert service.complete_registration(current.token, valid_code, **credentials)


def test_test_command_requires_explicit_send_and_does_not_echo_arguments(monkeypatch, capsys):
    monkeypatch.setattr(resend_email, "ResendEmailSender", lambda: pytest.fail("Aucun fournisseur attendu."))
    with pytest.raises(SystemExit) as exit_info:
        resend_email.main(["--to", RECIPIENT])
    assert exit_info.value.code == 2
    with pytest.raises(SystemExit) as misuse:
        resend_email.main(["--to", RECIPIENT, "--send", API_KEY])
    assert misuse.value.code == 2
    assert API_KEY not in capsys.readouterr().err


def test_test_command_marks_email_and_does_not_touch_database(configured, archive_path, monkeypatch, capsys):
    accounts.create_account(archive_path, "Jade", "phrase-test-uniquement")
    before = archive_path.read_bytes()
    monkeypatch.setenv("BRAWL_DB_PATH", str(archive_path))
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json=ACK)

    sender = _sender(handle)
    monkeypatch.setattr(resend_email, "ResendEmailSender", lambda: sender)
    assert resend_email.main(["--to", RECIPIENT, "--send"]) == 0
    [request] = requests
    payload = json.loads(request.content)
    assert payload["subject"].startswith("[Test] ")
    assert "Message de test" in payload["html"] and "Message de test" in payload["text"]
    assert resend_email.TEST_CODE in payload["html"] and resend_email.TEST_CODE in payload["text"]
    output = capsys.readouterr()
    assert output.out.strip() == "Email de test accepté par Resend." and output.err == ""
    assert archive_path.read_bytes() == before


def test_inactivity_notification_same_key_on_retry(configured):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json=ACK) if len(requests) > 1 else httpx.Response(503)

    _sender(handle).send_inactivity_notice(RECIPIENT, "fixture")
    assert [r.headers["idempotency-key"] for r in requests] == ["inactivity/fixture"] * 2
    payload = json.loads(requests[0].content)
    assert payload["to"] == [RECIPIENT]
    assert "30 jours" in payload["text"] and "fixture" not in payload["text"]
