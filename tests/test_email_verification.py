import re
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from threading import Barrier, Event

import pytest

from app import accounts, config, email_verification
from app.admin_access import is_admin, set_admin
from app.battle_archive import read_archive, save_battles
from app.email_verification import (
    EMAIL_CHECK_LIMIT,
    EMAIL_SEND_LIMIT,
    IP_CHECK_LIMIT,
    IP_SEND_LIMIT,
    EmailCodeDeliveryError,
    EmailCodeRateLimited,
    EmailVerificationError,
    RegistrationEmailVerification,
    migrate_email_verification,
)
from app.prestige_goals import save_prestige_goal
from app.trophy_history import save_trophy_points

EMAIL = "Jade@example.com"
IP = "192.0.2.1"
OTHER_IP = "192.0.2.2"
PASSWORD = "phrase-synthetique-jade"


@dataclass
class Clock:
    now: int = 1_800_000_000

    def __call__(self) -> int:
        return self.now


class Sender:
    def __init__(self):
        self.messages = []
        self.fail = False

    def send_code(self, email, code):
        self.messages.append((email, code))
        if self.fail:
            raise RuntimeError(f"Payload privé du fournisseur {email} {code}")

    @property
    def code(self):
        return self.messages[-1][1]


@pytest.fixture
def flow(archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", secrets.token_hex(32))
    clock, sender = Clock(), Sender()
    return RegistrationEmailVerification(archive_path, sender, clock=clock), clock, sender, accounts.new_token()


def _finish(service, request, code, context, *, ip=IP, username="Jade", password=PASSWORD):
    return service.complete_registration(
        request.token, code, context=context, ip=ip, username=username, password=password,
    )


def _rows(path, sql, parameters=()):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(sql, parameters).fetchall()


def test_migration_preserves_legacy_rows_sessions_and_admin_rights(archive_path, battlelog):
    session = accounts.create_account(archive_path, "Mathis", PASSWORD)
    second_session = accounts.create_account(archive_path, "Camille", PASSWORD)
    admin_id = set_admin(archive_path, "Mathis", enabled=True)
    assert accounts.save_primary_profile(archive_path, session, "#8JADE", "Jade")
    assert accounts.set_favorite(archive_path, session, "#9SACHA", name="Sacha")
    save_prestige_goal(archive_path, "#8JADE", 16000001, "Colt", 3, account_id=admin_id)
    save_trophy_points(archive_path, "#8JADE", {"trophies": 40000})
    save_battles(archive_path, "#8JADE", battlelog["items"][:1])

    old_columns = "id, username, username_key, password_hash, primary_tag, primary_name, created_at"
    original_schema = _rows(archive_path, "PRAGMA table_info(brawliprout_accounts)")
    assert [row[1] for row in original_schema] == old_columns.split(", ")
    tables = [
        "brawliprout_admins", "brawliprout_sessions", "brawliprout_favorites", "account_prestige_goals",
        "account_trophy_points", "battles",
    ]
    previous_rows = {table: _rows(archive_path, f"SELECT * FROM {table}") for table in tables}
    old_accounts = _rows(archive_path, f"SELECT {old_columns} FROM brawliprout_accounts ORDER BY id")

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(migrate_email_verification, [archive_path] * 4))
    migrate_email_verification(archive_path)

    assert _rows(archive_path, f"SELECT {old_columns} FROM brawliprout_accounts ORDER BY id") == old_accounts
    assert _rows(archive_path, "SELECT email, email_key, email_verified_at FROM brawliprout_accounts") == [
        (None, None, None), (None, None, None),
    ]
    assert {table: _rows(archive_path, f"SELECT * FROM {table}") for table in tables} == previous_rows
    assert _rows(archive_path, "PRAGMA foreign_key_check") == []
    assert accounts.read_account(archive_path, session).primary_tag == "#8JADE"
    assert accounts.read_account(archive_path, second_session).username == "Camille"
    assert is_admin(archive_path, admin_id) and not is_admin(archive_path, 2)
    assert accounts.authenticate(archive_path, "mathis", PASSWORD)
    assert read_archive(archive_path, "#8JADE") == (1, battlelog["items"][:1])


def test_migration_rolls_back_all_email_schema_changes_on_error(archive_path, monkeypatch):
    legacy = accounts.create_account(archive_path, "Mathis", PASSWORD)
    before = _rows(archive_path, "SELECT name, sql FROM sqlite_master ORDER BY name")
    with monkeypatch.context() as broken:
        broken.setattr(email_verification, "_EMAIL_SCHEMA", (
            *email_verification._EMAIL_SCHEMA, "CREATE INDEX impossible ON absente(colonne)",
        ))
        with pytest.raises(sqlite3.OperationalError, match="absente"):
            migrate_email_verification(archive_path)
    assert _rows(archive_path, "SELECT name, sql FROM sqlite_master ORDER BY name") == before
    assert accounts.read_account(archive_path, legacy).username == "Mathis"
    migrate_email_verification(archive_path)


def test_code_with_initial_zeros_creates_a_verified_account_only_once(flow, archive_path, monkeypatch, caplog):
    service, clock, sender, context = flow
    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda bound: 42)
    request = service.request_code("  Jade@EXAMPLE.Com  ", context=context, ip=IP)
    assert sender.messages == [(EMAIL, "000042")]
    assert request.expires_at == clock.now + 300 and request.token not in repr(request)
    [(token_hash, context_hash, code_mac, purpose)] = _rows(
        archive_path, "SELECT token_hash, context_hash, code_mac, purpose FROM brawliprout_email_verifications",
    )
    assert all(isinstance(value, bytes) and len(value) == 32 for value in (token_hash, context_hash, code_mac))
    assert token_hash != context_hash and purpose == "registration"
    assert _rows(archive_path, "SELECT id FROM brawliprout_accounts") == []
    assert b"000042" not in archive_path.read_bytes() and "000042" not in caplog.text

    clock.now += 299
    token = _finish(service, request, "000042", context, username=" Jade ")
    assert accounts.read_account(archive_path, token).username == "Jade"
    [(email, key, verified_at, password_hash, created_at)] = _rows(
        archive_path, "SELECT email, email_key, email_verified_at, password_hash, created_at FROM brawliprout_accounts",
    )
    assert (email, key, verified_at) == (EMAIL, EMAIL.casefold(), clock.now)
    assert created_at == clock.now
    assert password_hash.startswith("$argon2id$") and accounts.PASSWORDS.verify(password_hash, PASSWORD)
    assert _finish(service, request, "000042", context, username="Camille") is None


def test_expiration_at_300_seconds_and_cleanup_of_old_limits(flow, archive_path):
    service, clock, sender, context = flow
    expired = service.request_code(EMAIL, context=context, ip=IP)
    clock.now += 300
    assert _finish(service, expired, sender.code, context) is None
    assert _rows(archive_path, "SELECT token_hash FROM brawliprout_email_verifications") == []
    assert len(_rows(archive_path, "SELECT action FROM brawliprout_email_rate_events")) == 2
    service.request_code(EMAIL, context=context, ip=IP)
    clock.now += 3600
    assert service.cleanup_expired() == 1
    assert _rows(archive_path, "SELECT action FROM brawliprout_email_rate_events") == []


def test_resend_invalidates_the_old_token_and_digits(flow, monkeypatch):
    service, clock, sender, context = flow
    numbers = iter((42, 42, 123456))
    monkeypatch.setattr(email_verification.secrets, "randbelow", lambda bound: next(numbers))
    previous = service.request_code(EMAIL, context=context, ip=IP)
    clock.now += 60
    current = service.request_code(EMAIL, context=context, ip=IP)
    assert sender.messages == [(EMAIL, "000042"), (EMAIL, "123456")]
    assert _finish(service, previous, "000042", context) is None
    assert _finish(service, current, "000042", context) is None
    assert _finish(service, current, "123456", context)


def test_send_cooldown_and_rolling_hour_persist_across_contexts_and_restarts(flow, archive_path):
    service, clock, sender, context = flow
    start = clock.now
    service.request_code(EMAIL, context=context, ip=IP)
    restarted = RegistrationEmailVerification(archive_path, sender, clock=clock)
    other_context = accounts.new_token()
    clock.now += 59
    with pytest.raises(EmailCodeRateLimited) as denied:
        restarted.request_code(EMAIL.upper(), context=other_context, ip=OTHER_IP)
    assert denied.value.retry_after == 1
    for index in range(1, EMAIL_SEND_LIMIT):
        clock.now = start + 60 * index
        restarted.request_code(EMAIL.upper(), context=other_context, ip=OTHER_IP)
    clock.now = start + 3599
    with pytest.raises(EmailCodeRateLimited) as denied:
        restarted.request_code(EMAIL, context=context, ip=IP)
    assert denied.value.retry_after == 1 and len(sender.messages) == 5
    clock.now += 1
    assert restarted.request_code(EMAIL, context=context, ip=IP)


def test_send_ip_limit_across_addresses_and_ipv4_mapped_ipv6(flow, monkeypatch):
    service, _, sender, context = flow
    for index in range(IP_SEND_LIMIT):
        service.request_code(f"jade{index}@example.com", context=context, ip=IP)
    monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", secrets.token_hex(32))
    with pytest.raises(EmailCodeRateLimited) as denied:
        service.request_code(EMAIL, context=context, ip=f"::ffff:{IP}")
    assert denied.value.retry_after == 3600 and len(sender.messages) == IP_SEND_LIMIT
    assert service.request_code(EMAIL, context=context, ip=OTHER_IP)


def test_attempt_limit_survives_resend_and_a_new_context(flow, archive_path):
    service, clock, sender, context = flow
    first = service.request_code(EMAIL, context=context, ip=IP)
    incorrect = "000000" if sender.code != "000000" else "111111"
    for code in (incorrect, "４２"):
        assert _finish(service, first, code, context) is None
    clock.now += 60
    second = service.request_code(EMAIL, context=context, ip=IP)
    for _ in range(EMAIL_CHECK_LIMIT - 2):
        assert _finish(service, second, "\n00000", context) is None
    assert _finish(service, second, sender.code, context) is None

    restarted = RegistrationEmailVerification(archive_path, sender, clock=clock)
    other_context = accounts.new_token()
    clock.now += 60
    third = restarted.request_code(EMAIL, context=other_context, ip=OTHER_IP)
    assert _finish(restarted, third, sender.code, other_context, ip=OTHER_IP) is None
    clock.now += 3600
    fresh = restarted.request_code(EMAIL, context=other_context, ip=OTHER_IP)
    assert _finish(restarted, fresh, sender.code, other_context, ip=OTHER_IP)


def test_rotating_the_code_secret_invalidates_codes_and_preserves_quotas(flow, monkeypatch):
    service, clock, sender, context = flow
    before = service.request_code(EMAIL, context=context, ip=IP)
    previous_code = sender.code
    for _ in range(EMAIL_CHECK_LIMIT - 1):
        assert _finish(service, before, "invalide", context) is None

    monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", secrets.token_hex(32))
    assert _finish(service, before, previous_code, context) is None
    with pytest.raises(EmailCodeRateLimited) as denied:
        service.request_code(EMAIL, context=context, ip=OTHER_IP)
    assert denied.value.retry_after == 60

    clock.now += 60
    after = service.request_code(EMAIL, context=context, ip=OTHER_IP)
    assert _finish(service, after, "invalide", context, ip=OTHER_IP) is None
    assert _finish(service, after, sender.code, context, ip=OTHER_IP) is None


def test_recent_legacy_quota_events_still_count_with_their_original_secret(flow, archive_path):
    service, clock, sender, context = flow
    migrate_email_verification(archive_path)
    subject = email_verification._mac(config.load_email_code_secret(), "limit-email", EMAIL.casefold())
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute(
            "INSERT INTO brawliprout_email_rate_events (action, subject, occurred_at) VALUES ('send', ?, ?)",
            (subject, clock.now - 59),
        )
    with pytest.raises(EmailCodeRateLimited) as denied:
        service.request_code(EMAIL, context=context, ip=IP)
    assert denied.value.retry_after == 1
    assert sender.messages == []


def test_fifth_check_can_succeed_and_ip_limit_is_shared(flow):
    service, _, sender, context = flow
    for index in range(IP_CHECK_LIMIT // EMAIL_CHECK_LIMIT):
        request = service.request_code(f"jade{index}@example.com", context=context, ip=IP)
        for _ in range(EMAIL_CHECK_LIMIT):
            assert _finish(service, request, "invalide", context) is None
    request = service.request_code(EMAIL, context=context, ip=IP)
    assert _finish(service, request, sender.code, context) is None
    for _ in range(EMAIL_CHECK_LIMIT - 1):
        assert _finish(service, request, "invalide", context, ip=OTHER_IP) is None
    assert _finish(service, request, sender.code, context, ip=OTHER_IP)


def test_parallel_confirmation_creates_exactly_one_account_and_session(flow, archive_path):
    service, _, sender, context = flow
    request = service.request_code(EMAIL, context=context, ip=IP)
    barrier = Barrier(2)

    def finish(username):
        barrier.wait(timeout=5)
        return _finish(service, request, sender.code, context, username=username)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(finish, ["Jade", "Camille"]))
    [token] = [result for result in results if result]
    assert accounts.read_account(archive_path, token).username in {"Jade", "Camille"}
    assert len(_rows(archive_path, "SELECT id FROM brawliprout_accounts")) == 1
    assert len(_rows(archive_path, "SELECT token_hash FROM brawliprout_sessions")) == 1


def test_account_and_code_consumption_are_rolled_back_if_session_creation_fails(flow, archive_path, monkeypatch):
    service, _, sender, context = flow
    request = service.request_code(EMAIL, context=context, ip=IP)

    def fail_session(*args):
        raise sqlite3.OperationalError("Échec fictif")

    with monkeypatch.context() as failure:
        failure.setattr(accounts, "_add_session", fail_session)
        with pytest.raises(sqlite3.OperationalError, match="Échec fictif"):
            _finish(service, request, sender.code, context)
    assert _rows(archive_path, "SELECT id FROM brawliprout_accounts") == []
    assert _rows(archive_path, "SELECT state FROM brawliprout_email_verifications") == [("sent",)]
    assert _finish(service, request, sender.code, context)


@pytest.mark.parametrize("configured", [None, "", "fictif", "0" * 64, "z" * 64])
def test_missing_or_invalid_secret_fails_closed(configured, archive_path, monkeypatch):
    if configured is not None:
        monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", configured)
    sender = Sender()
    service = RegistrationEmailVerification(archive_path, sender, clock=Clock())
    context = accounts.new_token()
    with pytest.raises(config.ConfigurationError, match="BRAWL_EMAIL_CODE_SECRET"):
        service.request_code(EMAIL, context=context, ip=IP)
    with pytest.raises(config.ConfigurationError, match="BRAWL_EMAIL_CODE_SECRET"):
        service.complete_registration(
            accounts.new_token(), "000042", context=context, ip=IP, username="Jade", password=PASSWORD,
        )
    assert not archive_path.exists() and sender.messages == []


def test_sender_failure_keeps_quota_and_code_is_rejected(flow, archive_path, monkeypatch, caplog):
    service, clock, sender, context = flow
    sender.fail = True
    failed_token = accounts.new_token()
    with monkeypatch.context() as issued:
        issued.setattr(accounts, "new_token", lambda: failed_token)
        with pytest.raises(EmailCodeDeliveryError) as failure:
            service.request_code(EMAIL, context=context, ip=IP)
    assert failure.value.__context__ is None and EMAIL not in str(failure.value)
    assert sender.code not in str(failure.value) + caplog.text
    assert _rows(archive_path, "SELECT state FROM brawliprout_email_verifications") == [("retired",)]
    assert service.complete_registration(
        failed_token, sender.code, context=context, ip=IP, username="Jade", password=PASSWORD,
    ) is None
    with pytest.raises(EmailCodeRateLimited) as denied:
        service.request_code(EMAIL, context=context, ip=IP)
    assert denied.value.retry_after == 60 and len(sender.messages) == 1
    sender.fail = False
    clock.now += 60
    request = service.request_code(EMAIL, context=context, ip=IP)
    assert _finish(service, request, sender.code, context)


def test_late_provider_acknowledgement_does_not_restore_replaced_code(flow, archive_path):
    service, clock, sender, context = flow
    started, release = Event(), Event()

    class DelayedSender:
        def send_code(self, email, code):
            started.set()
            assert release.wait(timeout=5)

    delayed = RegistrationEmailVerification(archive_path, DelayedSender(), clock=clock)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(delayed.request_code, EMAIL, context=context, ip=IP)
        try:
            assert started.wait(timeout=5)
            assert _rows(archive_path, "SELECT state FROM brawliprout_email_verifications") == [("pending",)]
            clock.now += 60
            current = service.request_code(EMAIL, context=context, ip=IP)
        finally:
            release.set()
        with pytest.raises(EmailCodeDeliveryError):
            pending.result(timeout=5)
    assert _finish(service, current, sender.code, context)


def test_same_address_in_two_contexts_cannot_activate_a_third_partys_credentials(flow, archive_path):
    service, clock, sender, first_context = flow
    second_context = accounts.new_token()
    first = service.request_code(EMAIL, context=first_context, ip=IP)
    assert _finish(service, first, sender.code, second_context, username="Tiers") is None
    clock.now += 60
    second = service.request_code(EMAIL, context=second_context, ip=OTHER_IP)
    assert _finish(service, second, sender.code, first_context, username="Tiers") is None
    result = _finish(service, second, sender.code, second_context, ip=OTHER_IP)
    assert accounts.read_account(archive_path, result).username == "Jade"
    assert _rows(archive_path, "SELECT username FROM brawliprout_accounts") == [("Jade",)]


def test_verified_email_is_unique_and_requests_do_not_disclose_membership(flow, archive_path):
    service, clock, sender, context = flow
    original = service.request_code(EMAIL, context=context, ip=IP)
    assert _finish(service, original, sender.code, context)
    clock.now += 3600
    known = service.request_code(EMAIL.upper(), context=context, ip=IP)
    known_code = sender.code
    unknown = service.request_code("nouveau@example.net", context=context, ip=IP)
    assert known.expires_at == unknown.expires_at
    assert all(re.fullmatch(r"[0-9]{6}", code) for _, code in sender.messages)
    assert _finish(service, known, "invalide", context) is None
    assert _finish(service, unknown, "invalide", context) is None
    assert _finish(service, known, known_code, context, username="Camille") is None
    assert _finish(service, unknown, sender.code, context, username="Camille")
    assert _rows(archive_path, "SELECT email_key FROM brawliprout_accounts ORDER BY id") == [
        ("jade@example.com",), ("nouveau@example.net",),
    ]


@pytest.mark.parametrize("email", ["adresse-incomplete", "nom@example.com\r\nBcc: autre@example.net"])
def test_invalid_addresses_do_not_reserve_or_send(flow, archive_path, email):
    service, _, sender, context = flow
    with pytest.raises(EmailVerificationError, match="Adresse email invalide"):
        service.request_code(email, context=context, ip=IP)
    assert not archive_path.exists() and sender.messages == []
