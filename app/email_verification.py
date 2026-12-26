"""Codes email pour l'inscription et la réinitialisation d'un mot de passe."""

import hmac
import logging
import re
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from ipaddress import IPv6Address, ip_address
from pathlib import Path
from time import time
from typing import Protocol

from email_validator import EmailNotValidError, validate_email

from app import accounts
from app.config import ConfigurationError, load_email_code_secret

CODE_SECONDS = 300
RESEND_SECONDS = 60
EMAIL_CONTEXT_SECONDS = 15 * 60
WINDOW_SECONDS = 3600
EMAIL_SEND_LIMIT = 5
EMAIL_CHECK_LIMIT = 5
IP_SEND_LIMIT = 20
IP_CHECK_LIMIT = 50
REGISTRATION = "registration"
PASSWORD_RESET = "password_reset"
ACCOUNT_DELETION = "account_deletion"
logger = logging.getLogger(__name__)

_EMAIL_COLUMNS = (
    ("email", "TEXT"),
    ("email_key", "TEXT"),
    (
        "email_verified_at",
        "INTEGER CHECK (email_verified_at IS NULL OR (email IS NOT NULL AND email_key IS NOT NULL))",
    ),
)
_EMAIL_SCHEMA = (
    """
    CREATE UNIQUE INDEX IF NOT EXISTS brawliprout_verified_email
    ON brawliprout_accounts(email_key) WHERE email_verified_at IS NOT NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS brawliprout_email_verifications (
        token_hash BLOB PRIMARY KEY NOT NULL,
        context_hash BLOB NOT NULL,
        email TEXT NOT NULL,
        email_key TEXT NOT NULL,
        purpose TEXT NOT NULL,
        code_mac BLOB NOT NULL,
        expires_at INTEGER NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('pending', 'sent', 'retired'))
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS brawliprout_email_verification_scope
    ON brawliprout_email_verifications(context_hash, email_key, purpose)
    """,
    """
    CREATE INDEX IF NOT EXISTS brawliprout_email_verification_address
    ON brawliprout_email_verifications(email_key)
    """,
    """
    CREATE INDEX IF NOT EXISTS brawliprout_email_verification_expiry
    ON brawliprout_email_verifications(expires_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS brawliprout_email_rate_events (
        action TEXT NOT NULL,
        subject BLOB NOT NULL,
        occurred_at INTEGER NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS brawliprout_email_rate_subject
    ON brawliprout_email_rate_events(action, subject, occurred_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS brawliprout_email_rate_expiry
    ON brawliprout_email_rate_events(occurred_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS brawliprout_email_delivery_backoff (
        purpose TEXT PRIMARY KEY NOT NULL,
        retry_at INTEGER NOT NULL
    )
    """,
)
_REQUEST_COLUMNS = (
    ("context_expires_at", "INTEGER"),
    ("return_tag", "TEXT"),
    ("reset_account_id", "INTEGER REFERENCES brawliprout_accounts(id) ON DELETE CASCADE"),
    ("reset_email_binding", "BLOB"),
    ("owner_account_id", "INTEGER REFERENCES brawliprout_accounts(id) ON DELETE CASCADE"),
)


class EmailVerificationError(ValueError):
    pass


class EmailCodeRateLimited(EmailVerificationError):
    def __init__(self, retry_after: int):
        super().__init__("Trop de demandes de code. Réessaie plus tard.")
        self.retry_after = retry_after


class EmailCodeDeliveryError(EmailVerificationError):
    def __init__(self, message: str, *, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class EmailCodeSender(Protocol):
    def send_code(self, email: str, code: str) -> None:
        """Renvoie après acceptation de l'envoi ou lève une exception, sans journaliser le code."""
        ...


class PasswordResetSender(Protocol):
    def send_password_reset_code(self, email: str, code: str) -> None: ...

    def send_password_changed(self, email: str) -> None: ...


@dataclass(frozen=True)
class EmailCodeRequest:
    token: str = field(repr=False)
    expires_at: int


@dataclass(frozen=True)
class EmailChallenge:
    email: str = field(repr=False)
    expires_at: int
    state: str
    return_tag: str | None

    @property
    def resend_at(self) -> int:
        return self.expires_at - CODE_SECONDS + RESEND_SECONDS


@dataclass(frozen=True)
class RegistrationCompletion:
    session_token: str | None = field(default=None, repr=False)
    error: str | None = None
    retry_after: int = 0


@dataclass(frozen=True)
class PasswordResetCompletion:
    email: str | None = field(default=None, repr=False)
    retry_after: int = 0


@dataclass(frozen=True)
class PendingEmailCode:
    request: EmailCodeRequest
    email: str = field(repr=False)
    code: str = field(repr=False)


@dataclass(frozen=True)
class _VerifiedCode:
    token_hash: bytes = field(repr=False)
    email: str = field(repr=False)
    email_key: str = field(repr=False)
    account_id: int | None
    email_binding: bytes | None = field(repr=False)


def _add_columns(connection: sqlite3.Connection, table: str, definitions: tuple[tuple[str, str], ...]) -> set[str]:
    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    added = set()
    for column, definition in definitions:
        if column not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            added.add(column)
    return added


def _link_existing_requests(connection: sqlite3.Connection) -> None:
    connection.execute(
        "CREATE INDEX IF NOT EXISTS brawliprout_email_verification_owner ON brawliprout_email_verifications(owner_account_id)",
    )
    connection.execute(
        "UPDATE brawliprout_email_verifications SET owner_account_id = reset_account_id WHERE reset_account_id IS NOT NULL",
    )
    if connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'brawliprout_account_email_changes'",
    ).fetchone():
        connection.execute(
            """
            UPDATE brawliprout_email_verifications AS v SET owner_account_id = (
                SELECT c.account_id FROM brawliprout_account_email_changes c WHERE c.context_hash = v.context_hash
            )
            WHERE v.purpose IN ('account_email_add', 'account_email_old', 'account_email_new')
            """,
        )
    # Sans la demande parente, ces anciens codes de changement ne peuvent plus servir.
    connection.execute(
        """
        DELETE FROM brawliprout_email_verifications
        WHERE owner_account_id IS NULL AND purpose IN ('account_email_add', 'account_email_old', 'account_email_new')
        """,
    )


@contextmanager
def _transaction(path: Path):
    with accounts._write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _add_columns(connection, "brawliprout_accounts", _EMAIL_COLUMNS)
        for statement in _EMAIL_SCHEMA:
            connection.execute(statement)
        if "owner_account_id" in _add_columns(connection, "brawliprout_email_verifications", _REQUEST_COLUMNS):
            _link_existing_requests(connection)
        yield connection


def migrate_email_verification(path: Path) -> None:
    """Ajoute le schéma email sans reconstruire les tables existantes."""
    with _transaction(path):
        pass


def normalize_email(email: str) -> str:
    try:
        address = validate_email(email.strip(), allow_smtputf8=False, check_deliverability=False)
    except EmailNotValidError:
        raise EmailVerificationError("Adresse email invalide.") from None
    return address.ascii_email


def _normalized_ip(ip: str) -> str:
    try:
        address = ip_address(ip)
    except ValueError:
        raise EmailVerificationError("Adresse IP indisponible.") from None
    if isinstance(address, IPv6Address):
        if address.scope_id is not None:
            raise EmailVerificationError("Adresse IP indisponible.")
        address = address.ipv4_mapped or address
    return str(address)


def _mac(secret: bytes, *parts: str) -> bytes:
    return hmac.digest(secret, "\0".join(parts).encode("utf-8"), "sha256")


def _code_mac(secret: bytes, purpose: str, token_hash: bytes, context_hash: bytes, email_key: str, code: str) -> bytes:
    return _mac(secret, "code", purpose, token_hash.hex(), context_hash.hex(), email_key, code)


def _email_binding(secret: bytes, account_id: int, email: str, email_verified_at: int) -> bytes:
    return _mac(secret, "password-reset-email", str(account_id), email, str(email_verified_at))


def _delivery_delay(connection: sqlite3.Connection, purpose: str, now: int) -> int:
    row = connection.execute(
        "SELECT retry_at FROM brawliprout_email_delivery_backoff WHERE purpose = ?", (purpose,),
    ).fetchone()
    return max(0, row[0] - now) if row is not None else 0


def _cleanup(connection: sqlite3.Connection, now: int) -> int:
    connection.execute("DELETE FROM brawliprout_email_rate_events WHERE occurred_at <= ?", (now - WINDOW_SECONDS,))
    connection.execute("DELETE FROM brawliprout_email_delivery_backoff WHERE retry_at <= ?", (now,))
    deleted = connection.execute(
        "DELETE FROM brawliprout_email_verifications WHERE COALESCE(context_expires_at, expires_at) <= ?", (now,),
    ).rowcount
    # Le contexte conserve l'adresse pour le renvoi et évite de répéter un code précédent.
    connection.execute(
        """
        UPDATE brawliprout_email_verifications SET state = 'retired'
        WHERE expires_at <= ? AND state != 'retired'
        """,
        (now,),
    )
    return deleted


def _reserve(
    connection: sqlite3.Connection, secret: bytes, now: int, action: str, email_key: str, ip: str,
    *, email_limit: int, ip_limit: int, cooldown: int = 0, account_id: int | None = None,
) -> int:
    limits = [
        ("email", email_key, email_limit, cooldown),
        ("ip", ip, ip_limit, 0),
    ]
    if account_id is not None:
        limits.append(("account", str(account_id), email_limit, 0))
    subjects = []
    retry_after = 0
    for kind, value, limit, delay in limits:
        # Le sujet reste stable lors des rotations de la clé des codes.
        subject = sha256(f"brawliprout:email-quotas:{kind}\0{value}".encode("utf-8")).digest()
        subjects.append(subject)
        legacy = _mac(secret, f"limit-{kind}", value)
        count, oldest, newest = connection.execute(
            """
            SELECT COUNT(*), MIN(occurred_at), MAX(occurred_at)
            FROM brawliprout_email_rate_events WHERE action = ? AND subject IN (?, ?)
            """,
            (action, subject, legacy),
        ).fetchone()
        if count >= limit:
            retry_after = max(retry_after, oldest + WINDOW_SECONDS - now)
        if count and delay:
            retry_after = max(retry_after, newest + delay - now)
    if retry_after == 0:
        connection.executemany(
            "INSERT INTO brawliprout_email_rate_events (action, subject, occurred_at) VALUES (?, ?, ?)",
            ((action, subject, now) for subject in subjects),
        )
    return retry_after


def _send_code(send: Callable[[str, str], None], email: str, code: str) -> tuple[bool, int | None]:
    try:
        send(email, code)
    except EmailCodeDeliveryError as error:
        return False, error.retry_after
    except Exception:
        return False, None
    return True, None


def _insert_code(
    connection: sqlite3.Connection, secret: bytes, now: int, purpose: str, context_hash: bytes, email: str,
    *, context_expires_at: int | None = None, return_tag: str | None = None,
    owner_account_id: int | None = None,
) -> PendingEmailCode:
    email_key = email.casefold()
    token = accounts.new_token()
    token_hash = _mac(secret, "request", token)
    expires_at = now + CODE_SECONDS
    earlier = connection.execute(
        """
        SELECT purpose, token_hash, context_hash, email_key, code_mac FROM brawliprout_email_verifications
        WHERE email_key = ? OR context_hash = ?
        """,
        (email_key, context_hash),
    ).fetchall()
    while True:
        code = f"{secrets.randbelow(1_000_000):06d}"
        if not any(
            hmac.compare_digest(previous, _code_mac(secret, usage, prior_token, prior_context, prior_email, code))
            for usage, prior_token, prior_context, prior_email, previous in earlier
        ):
            break
    connection.execute(
        """
        UPDATE brawliprout_email_verifications SET state = 'retired'
        WHERE context_hash = ? AND purpose = ?
            AND (email_key = ? OR (? AND context_expires_at IS NOT NULL))
        """,
        (context_hash, purpose, email_key, context_expires_at is not None),
    )
    connection.execute(
        """
        INSERT INTO brawliprout_email_verifications
            (token_hash, context_hash, email, email_key, purpose, code_mac, expires_at, state,
             context_expires_at, return_tag)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (token_hash, context_hash, email, email_key, purpose,
         _code_mac(secret, purpose, token_hash, context_hash, email_key, code), expires_at,
         context_expires_at, return_tag),
    )
    if owner_account_id is not None:
        connection.execute(
            "UPDATE brawliprout_email_verifications SET owner_account_id = ? WHERE token_hash = ?",
            (owner_account_id, token_hash),
        )
    return PendingEmailCode(EmailCodeRequest(token, expires_at), email, code)


def _record_delivery(
    path: Path, purpose: str, token: str, delivered: bool, delay: int | None, *, clock: Callable[[], float],
) -> tuple[bool, int | None]:
    token_hash = _mac(load_email_code_secret(), "request", token)
    with _transaction(path) as connection:
        now = int(clock())
        updated = connection.execute(
            """
            UPDATE brawliprout_email_verifications SET state = ?
            WHERE token_hash = ? AND purpose = ? AND state = 'pending' AND expires_at > ?
              AND COALESCE(context_expires_at, expires_at) > ?
            """,
            ("sent" if delivered else "retired", token_hash, purpose, now, now),
        ).rowcount
        if delay is not None:
            connection.execute(
                """
                INSERT INTO brawliprout_email_delivery_backoff (purpose, retry_at) VALUES (?, ?)
                ON CONFLICT(purpose) DO UPDATE SET retry_at = max(retry_at, excluded.retry_at)
                """,
                (purpose, now + max(1, delay)),
            )
            delay = _delivery_delay(connection, purpose, now)
    return bool(updated), delay


def _verify_code(
    connection: sqlite3.Connection, secret: bytes, now: int, purpose: str,
    token_hash: bytes, code: str, context_hash: bytes, ip: str, *, account_id: int | None = None,
) -> tuple[_VerifiedCode | None, int]:
    challenge = connection.execute(
        """
        SELECT email, email_key, code_mac, state, reset_account_id, reset_email_binding
        FROM brawliprout_email_verifications
        WHERE token_hash = ? AND context_hash = ? AND purpose = ? AND expires_at > ?
        """,
        (token_hash, context_hash, purpose, now),
    ).fetchone()
    if challenge is None:
        return None, 0
    email, email_key, expected, state, reset_account_id, binding = challenge
    if purpose != PASSWORD_RESET and state != "sent":
        return None, 0
    # Pour la récupération, un code non envoyé consomme le même quota.
    delay = _reserve(
        connection, secret, now, "check", email_key, ip,
        email_limit=EMAIL_CHECK_LIMIT, ip_limit=IP_CHECK_LIMIT, account_id=account_id,
    )
    if delay:
        return None, delay
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        return None, 0
    matches = hmac.compare_digest(expected, _code_mac(secret, purpose, token_hash, context_hash, email_key, code))
    if not matches or state != "sent":
        return None, 0
    return _VerifiedCode(token_hash, email, email_key, reset_account_id, binding), 0


def _revoke_password_resets(
    connection: sqlite3.Connection, account_id: int, email_key: str | None, new_email_key: str | None = None,
) -> None:
    # Révoque aussi les envois planifiés qui n'ont pas encore résolu leur destinataire.
    connection.execute(
        """
        UPDATE brawliprout_email_verifications
        SET state = 'retired', reset_account_id = NULL, reset_email_binding = NULL,
            owner_account_id = coalesce(owner_account_id, ?)
        WHERE purpose = ? AND (reset_account_id = ? OR email_key IN (?, ?))
        """,
        (account_id, PASSWORD_RESET, account_id, email_key, new_email_key),
    )


class _EmailVerification:
    _purpose: str

    def __init__(self, path: Path, *, clock: Callable[[], float]):
        self._path = path
        self._clock = clock

    def _issue_code(
        self, email: str, *, context: str, ip: str,
        keep_context: bool = False, return_tag: str | None = None,
    ) -> PendingEmailCode:
        secret = load_email_code_secret()
        if not accounts.valid_token(context):
            raise EmailVerificationError("Contexte d’inscription invalide.")
        email = normalize_email(email)
        email_key = email.casefold()
        ip = _normalized_ip(ip)
        context_hash = _mac(secret, "context", context)

        with _transaction(self._path) as connection:
            now = int(self._clock())
            _cleanup(connection, now)
            if self._purpose == REGISTRATION:
                delay = _delivery_delay(connection, REGISTRATION, now)
                if delay:
                    raise EmailCodeDeliveryError("Envoi du code temporairement limité.", retry_after=delay)
                if keep_context and connection.execute(
                    """
                    SELECT 1 FROM brawliprout_email_verifications
                    WHERE context_hash = ? AND purpose = ? AND context_expires_at IS NOT NULL AND state = 'pending'
                    """,
                    (context_hash, REGISTRATION),
                ).fetchone():
                    raise EmailCodeRateLimited(RESEND_SECONDS)
            delay = _reserve(
                connection, secret, now, "send", email_key, ip,
                email_limit=EMAIL_SEND_LIMIT, ip_limit=IP_SEND_LIMIT, cooldown=RESEND_SECONDS,
            )
            if delay:
                raise EmailCodeRateLimited(delay)
            context_expires_at = now + EMAIL_CONTEXT_SECONDS if keep_context else None
            return _insert_code(
                connection, secret, now, self._purpose, context_hash, email,
                context_expires_at=context_expires_at, return_tag=return_tag,
            )

    def challenge(self, token: str, *, context: str) -> EmailChallenge | None:
        secret = load_email_code_secret()
        if not accounts.valid_token(token) or not accounts.valid_token(context) or not self._path.is_file():
            return None
        try:
            with accounts._read_accounts(self._path) as connection:
                row = connection.execute(
                    """
                    SELECT email, expires_at, state, return_tag FROM brawliprout_email_verifications
                    WHERE token_hash = ? AND context_hash = ? AND purpose = ?
                        AND context_expires_at > ? AND (purpose = ? OR state != 'pending')
                    """,
                    (_mac(secret, "request", token), _mac(secret, "context", context),
                     self._purpose, int(self._clock()), PASSWORD_RESET),
                ).fetchone()
        except sqlite3.OperationalError as error:
            if str(error) in {"no such table: brawliprout_email_verifications", "no such column: return_tag"}:
                return None
            raise
        return EmailChallenge(*row) if row is not None else None

    def cancel(self, context: str) -> None:
        secret = load_email_code_secret()
        if accounts.valid_token(context) and self._path.is_file():
            with _transaction(self._path) as connection:
                connection.execute(
                    "DELETE FROM brawliprout_email_verifications WHERE context_hash = ? AND purpose = ?",
                    (_mac(secret, "context", context), self._purpose),
                )

    def _check_code(
        self, connection: sqlite3.Connection, secret: bytes, now: int,
        token: str, code: str, context: str, ip: str,
    ) -> tuple[_VerifiedCode | None, int]:
        _cleanup(connection, now)
        token_hash = _mac(secret, "request", token)
        context_hash = _mac(secret, "context", context)
        return _verify_code(connection, secret, now, self._purpose, token_hash, code, context_hash, ip)

    def cleanup_expired(self) -> int:
        load_email_code_secret()
        with _transaction(self._path) as connection:
            return _cleanup(connection, int(self._clock()))


class RegistrationEmailVerification(_EmailVerification):
    _purpose = REGISTRATION

    def __init__(self, path: Path, sender: EmailCodeSender, *, clock: Callable[[], float] = time):
        super().__init__(path, clock=clock)
        self._sender = sender

    def delivery_retry_after(self) -> int:
        if not self._path.is_file():
            return 0
        try:
            with accounts._read_accounts(self._path) as connection:
                return _delivery_delay(connection, REGISTRATION, int(self._clock()))
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: brawliprout_email_delivery_backoff":
                return 0
            raise

    def request_code(
        self, email: str, *, context: str, ip: str,
        keep_context: bool = False, return_tag: str | None = None,
    ) -> EmailCodeRequest:
        pending = self._issue_code(email, context=context, ip=ip, keep_context=keep_context, return_tag=return_tag)
        delivered, delay = _send_code(self._sender.send_code, pending.email, pending.code)
        updated, delay = _record_delivery(self._path, REGISTRATION, pending.request.token, delivered, delay, clock=self._clock)
        if not delivered or not updated:
            raise EmailCodeDeliveryError("Envoi du code indisponible. Réessaie plus tard.", retry_after=delay)
        return pending.request

    def complete_registration(
        self, token: str, code: str, *, context: str, ip: str, username: str, password: str,
    ) -> str | None:
        return self.confirm_registration(
            token, code, context=context, ip=ip, username=username, password=password,
        ).session_token

    def confirm_registration(
        self, token: str, code: str, *, context: str, ip: str, username: str, password: str,
        device: accounts.SessionDevice | None = None,
    ) -> RegistrationCompletion:
        """Crée le compte vérifié et sa session après preuve, dans la même transaction."""
        secret = load_email_code_secret()
        if not accounts.valid_token(token) or not accounts.valid_token(context):
            return RegistrationCompletion(error="invalid")
        username = accounts.validate_registration(username, password)
        ip = _normalized_ip(ip)
        with _transaction(self._path) as connection:
            now = int(self._clock())
            proof, delay = self._check_code(connection, secret, now, token, code, context, ip)
            if delay:
                return RegistrationCompletion(error="rate_limited", retry_after=delay)
            if proof is None:
                return RegistrationCompletion(error="invalid")

            accounts.ensure_account_created_at(connection)
            created = connection.execute(
                """
                INSERT INTO brawliprout_accounts
                    (username, username_key, password_hash, email, email_key, email_verified_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
                """,
                (username, username.casefold(), accounts.PASSWORDS.hash(password), proof.email, proof.email_key, now, now),
            )
            if not created.rowcount:
                verified_email = connection.execute(
                    "SELECT 1 FROM brawliprout_accounts WHERE email_key = ? AND email_verified_at IS NOT NULL",
                    (proof.email_key,),
                ).fetchone()
                return RegistrationCompletion(error="unavailable" if verified_email else "username")
            connection.execute(
                """
                DELETE FROM brawliprout_email_verifications
                WHERE token_hash = ? OR (context_hash = ? AND purpose = ? AND context_expires_at IS NOT NULL)
                """,
                (proof.token_hash, _mac(secret, "context", context), REGISTRATION),
            )
            return RegistrationCompletion(session_token=accounts._add_session(connection, created.lastrowid, device))


class PasswordResetVerification(_EmailVerification):
    _purpose = PASSWORD_RESET

    def __init__(self, path: Path, sender: PasswordResetSender, *, clock: Callable[[], float] = time):
        super().__init__(path, clock=clock)
        self._sender = sender

    def prepare(self, email: str, *, context: str, ip: str) -> PendingEmailCode:
        # La réponse HTTP est identique pour toute adresse valide. La recherche
        # du destinataire est reportée à la tâche d'envoi qui suit la réponse.
        return self._issue_code(email, context=context, ip=ip, keep_context=True)

    def _bind_recipient(self, token: str) -> str | None:
        secret = load_email_code_secret()
        token_hash = _mac(secret, "request", token)
        with _transaction(self._path) as connection:
            now = int(self._clock())
            if _delivery_delay(connection, PASSWORD_RESET, now):
                return None
            account = connection.execute(
                """
                SELECT a.id, a.email, a.email_verified_at
                FROM brawliprout_email_verifications AS v
                JOIN brawliprout_accounts AS a ON a.email_key = v.email_key AND a.email_verified_at IS NOT NULL
                WHERE v.token_hash = ? AND v.purpose = ? AND v.state = 'pending'
                    AND v.expires_at > ? AND v.reset_account_id IS NULL
                    AND a.email_verified_at <= v.expires_at - ?
                """,
                (token_hash, PASSWORD_RESET, now, CODE_SECONDS),
            ).fetchone()
            if account is None:
                return None
            account_id, email, verified_at = account
            connection.execute(
                """
                UPDATE brawliprout_email_verifications SET owner_account_id = ?, reset_account_id = ?, reset_email_binding = ?
                WHERE token_hash = ?
                """,
                (account_id, account_id, _email_binding(secret, account_id, email, verified_at), token_hash),
            )
            return email

    def deliver(self, pending: PendingEmailCode) -> None:
        """Tâche après réponse HTTP. Une absence d'envoi reste privée."""
        try:
            email = self._bind_recipient(pending.request.token)
            if email is None:
                return
            delivered, delay = _send_code(self._sender.send_password_reset_code, email, pending.code)
            _record_delivery(self._path, PASSWORD_RESET, pending.request.token, delivered, delay, clock=self._clock)
            if not delivered:
                logger.warning("Échec de l’envoi d’un code de récupération.")
        except (sqlite3.Error, OSError, ConfigurationError):
            logger.warning("Envoi d’un code de récupération indisponible.")

    def confirm(self, token: str, code: str, *, context: str, ip: str, password: str) -> PasswordResetCompletion:
        secret = load_email_code_secret()
        if not accounts.valid_token(token) or not accounts.valid_token(context):
            return PasswordResetCompletion()
        accounts.validate_password(password)
        ip = _normalized_ip(ip)
        with _transaction(self._path) as connection:
            now = int(self._clock())
            proof, delay = self._check_code(connection, secret, now, token, code, context, ip)
            if proof is None or proof.account_id is None or proof.email_binding is None:
                return PasswordResetCompletion(retry_after=delay)
            identity = connection.execute(
                """
                SELECT email, email_verified_at FROM brawliprout_accounts
                WHERE id = ? AND email_key = ? AND email_verified_at IS NOT NULL
                """,
                (proof.account_id, proof.email_key),
            ).fetchone()
            if identity is None or not hmac.compare_digest(
                proof.email_binding, _email_binding(secret, proof.account_id, *identity),
            ):
                return PasswordResetCompletion()
            connection.execute(
                "UPDATE brawliprout_accounts SET password_hash = ? WHERE id = ?",
                (accounts.PASSWORDS.hash(password), proof.account_id),
            )
            connection.execute("DELETE FROM brawliprout_sessions WHERE account_id = ?", (proof.account_id,))
            from app.retention_state import activity
            activity(connection, proof.account_id, now)
            _revoke_password_resets(connection, proof.account_id, proof.email_key)
            return PasswordResetCompletion(email=identity[0])

    def notify(self, email: str) -> None:
        try:
            self._sender.send_password_changed(email)
        except Exception:
            logger.warning("Notification de changement de mot de passe indisponible.")
