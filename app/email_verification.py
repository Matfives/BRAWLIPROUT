"""Vérification d'une adresse lors d'une inscription, sans transport intégré."""

import hmac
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
from app.config import load_email_code_secret

CODE_SECONDS = 300
RESEND_SECONDS = 60
REGISTRATION_CONTEXT_SECONDS = 15 * 60
WINDOW_SECONDS = 3600
EMAIL_SEND_LIMIT = 5
EMAIL_CHECK_LIMIT = 5
IP_SEND_LIMIT = 20
IP_CHECK_LIMIT = 50
PURPOSE = "registration"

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
_REQUEST_COLUMNS = (("context_expires_at", "INTEGER"), ("return_tag", "TEXT"))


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


@dataclass(frozen=True)
class EmailCodeRequest:
    token: str = field(repr=False)
    expires_at: int


@dataclass(frozen=True)
class RegistrationChallenge:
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


def _add_columns(connection: sqlite3.Connection, table: str, definitions: tuple[tuple[str, str], ...]) -> None:
    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    for column, definition in definitions:
        if column not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


@contextmanager
def _transaction(path: Path):
    with accounts._write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _add_columns(connection, "brawliprout_accounts", _EMAIL_COLUMNS)
        for statement in _EMAIL_SCHEMA:
            connection.execute(statement)
        _add_columns(connection, "brawliprout_email_verifications", _REQUEST_COLUMNS)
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


def _code_mac(secret: bytes, token_hash: bytes, context_hash: bytes, email_key: str, code: str) -> bytes:
    return _mac(secret, "code", PURPOSE, token_hash.hex(), context_hash.hex(), email_key, code)


def _delivery_delay(connection: sqlite3.Connection, now: int) -> int:
    row = connection.execute(
        "SELECT retry_at FROM brawliprout_email_delivery_backoff WHERE purpose = ?", (PURPOSE,),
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
    *, email_limit: int, ip_limit: int, cooldown: int = 0,
) -> int:
    limits = (
        ("email", email_key, email_limit, cooldown),
        ("ip", ip, ip_limit, 0),
    )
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


class RegistrationEmailVerification:
    """Le contexte vient d'un cookie serveur distinct du jeton de demande."""

    def __init__(self, path: Path, sender: EmailCodeSender, *, clock: Callable[[], float] = time):
        self._path = path
        self._sender = sender
        self._clock = clock

    def delivery_retry_after(self) -> int:
        if not self._path.is_file():
            return 0
        try:
            with accounts._read_accounts(self._path) as connection:
                return _delivery_delay(connection, int(self._clock()))
        except sqlite3.OperationalError as error:
            if str(error) == "no such table: brawliprout_email_delivery_backoff":
                return 0
            raise

    def request_code(
        self, email: str, *, context: str, ip: str,
        keep_context: bool = False, return_tag: str | None = None,
    ) -> EmailCodeRequest:
        secret = load_email_code_secret()
        if not accounts.valid_token(context):
            raise EmailVerificationError("Contexte d’inscription invalide.")
        email = normalize_email(email)
        email_key = email.casefold()
        ip = _normalized_ip(ip)
        context_hash = _mac(secret, "context", context)
        token = accounts.new_token()
        token_hash = _mac(secret, "request", token)

        with _transaction(self._path) as connection:
            now = int(self._clock())
            _cleanup(connection, now)
            delay = _delivery_delay(connection, now)
            if delay:
                raise EmailCodeDeliveryError("Envoi du code temporairement limité.", retry_after=delay)
            if keep_context and connection.execute(
                """
                SELECT 1 FROM brawliprout_email_verifications
                WHERE context_hash = ? AND purpose = ? AND context_expires_at IS NOT NULL AND state = 'pending'
                """,
                (context_hash, PURPOSE),
            ).fetchone():
                raise EmailCodeRateLimited(RESEND_SECONDS)
            delay = _reserve(
                connection, secret, now, "send", email_key, ip,
                email_limit=EMAIL_SEND_LIMIT, ip_limit=IP_SEND_LIMIT, cooldown=RESEND_SECONDS,
            )
            if delay:
                raise EmailCodeRateLimited(delay)
            expires_at = now + CODE_SECONDS
            context_expires_at = now + REGISTRATION_CONTEXT_SECONDS if keep_context else None
            scope = (context_hash, email_key, PURPOSE)
            earlier = connection.execute(
                """
                SELECT token_hash, code_mac FROM brawliprout_email_verifications
                WHERE context_hash = ? AND email_key = ? AND purpose = ?
                """,
                scope,
            ).fetchall()
            while True:
                code = f"{secrets.randbelow(1_000_000):06d}"
                if not any(
                    hmac.compare_digest(previous, _code_mac(secret, previous_hash, context_hash, email_key, code))
                    for previous_hash, previous in earlier
                ):
                    break
            connection.execute(
                """
                UPDATE brawliprout_email_verifications SET state = 'retired'
                WHERE context_hash = ? AND email_key = ? AND purpose = ?
                """,
                scope,
            )
            if keep_context:
                # Un navigateur ne peut confirmer que le dernier envoi de son inscription.
                connection.execute(
                    """
                    UPDATE brawliprout_email_verifications SET state = 'retired'
                    WHERE context_hash = ? AND purpose = ? AND context_expires_at IS NOT NULL
                    """,
                    (context_hash, PURPOSE),
                )
            connection.execute(
                """
                INSERT INTO brawliprout_email_verifications
                    (token_hash, context_hash, email, email_key, purpose, code_mac, expires_at, state,
                     context_expires_at, return_tag)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (token_hash, context_hash, email, email_key, PURPOSE,
                 _code_mac(secret, token_hash, context_hash, email_key, code), expires_at,
                 context_expires_at, return_tag),
            )

        # Le fournisseur intervient après la réservation et hors du verrou SQLite.
        # Le même chemin est utilisé que l'adresse soit déjà vérifiée ou non.
        delivery_delay = None
        try:
            self._sender.send_code(email, code)
        except EmailCodeDeliveryError as error:
            delivered = False
            delivery_delay = error.retry_after
        except Exception:
            delivered = False
        else:
            delivered = True
        with _transaction(self._path) as connection:
            now = int(self._clock())
            updated = connection.execute(
                """
                UPDATE brawliprout_email_verifications SET state = ?
                WHERE token_hash = ? AND state = 'pending' AND expires_at > ?
                """,
                ("sent" if delivered else "retired", token_hash, now),
            ).rowcount
            if delivery_delay is not None:
                connection.execute(
                    """
                    INSERT INTO brawliprout_email_delivery_backoff (purpose, retry_at) VALUES (?, ?)
                    ON CONFLICT(purpose) DO UPDATE SET retry_at = max(retry_at, excluded.retry_at)
                    """,
                    (PURPOSE, now + max(1, delivery_delay)),
                )
                delivery_delay = _delivery_delay(connection, now)
        if not delivered or not updated:
            raise EmailCodeDeliveryError("Envoi du code indisponible. Réessaie plus tard.", retry_after=delivery_delay)
        return EmailCodeRequest(token, expires_at)

    def registration_challenge(self, token: str, *, context: str) -> RegistrationChallenge | None:
        secret = load_email_code_secret()
        if not accounts.valid_token(token) or not accounts.valid_token(context) or not self._path.is_file():
            return None
        try:
            with accounts._read_accounts(self._path) as connection:
                row = connection.execute(
                    """
                    SELECT email, expires_at, state, return_tag FROM brawliprout_email_verifications
                    WHERE token_hash = ? AND context_hash = ? AND purpose = ?
                        AND context_expires_at > ? AND state IN ('sent', 'retired')
                    """,
                    (_mac(secret, "request", token), _mac(secret, "context", context), PURPOSE, int(self._clock())),
                ).fetchone()
        except sqlite3.OperationalError as error:
            if str(error) in {"no such table: brawliprout_email_verifications", "no such column: return_tag"}:
                return None
            raise
        return RegistrationChallenge(*row) if row is not None else None

    def cancel_registration(self, context: str) -> None:
        secret = load_email_code_secret()
        if accounts.valid_token(context) and self._path.is_file():
            with _transaction(self._path) as connection:
                connection.execute(
                    "DELETE FROM brawliprout_email_verifications WHERE context_hash = ? AND purpose = ?",
                    (_mac(secret, "context", context), PURPOSE),
                )

    def complete_registration(
        self, token: str, code: str, *, context: str, ip: str, username: str, password: str,
    ) -> str | None:
        return self.confirm_registration(
            token, code, context=context, ip=ip, username=username, password=password,
        ).session_token

    def confirm_registration(
        self, token: str, code: str, *, context: str, ip: str, username: str, password: str,
    ) -> RegistrationCompletion:
        """Crée le compte vérifié et sa session après preuve, dans la même transaction."""
        secret = load_email_code_secret()
        if not accounts.valid_token(token) or not accounts.valid_token(context):
            return RegistrationCompletion(error="invalid")
        username = accounts.validate_registration(username, password)
        ip = _normalized_ip(ip)
        token_hash = _mac(secret, "request", token)
        context_hash = _mac(secret, "context", context)
        with _transaction(self._path) as connection:
            now = int(self._clock())
            _cleanup(connection, now)
            challenge = connection.execute(
                """
                SELECT email, email_key, code_mac FROM brawliprout_email_verifications
                WHERE token_hash = ? AND context_hash = ? AND purpose = ? AND state = 'sent' AND expires_at > ?
                """,
                (token_hash, context_hash, PURPOSE, now),
            ).fetchone()
            if challenge is None:
                return RegistrationCompletion(error="invalid")
            email, email_key, expected = challenge
            delay = _reserve(
                connection, secret, now, "check", email_key, ip,
                email_limit=EMAIL_CHECK_LIMIT, ip_limit=IP_CHECK_LIMIT,
            )
            if delay:
                return RegistrationCompletion(error="rate_limited", retry_after=delay)
            if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
                return RegistrationCompletion(error="invalid")
            if not hmac.compare_digest(expected, _code_mac(secret, token_hash, context_hash, email_key, code)):
                return RegistrationCompletion(error="invalid")

            created = connection.execute(
                """
                INSERT INTO brawliprout_accounts
                    (username, username_key, password_hash, email, email_key, email_verified_at)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
                """,
                (username, username.casefold(), accounts.PASSWORDS.hash(password), email, email_key, now),
            )
            if not created.rowcount:
                verified_email = connection.execute(
                    "SELECT 1 FROM brawliprout_accounts WHERE email_key = ? AND email_verified_at IS NOT NULL",
                    (email_key,),
                ).fetchone()
                return RegistrationCompletion(error="unavailable" if verified_email else "username")
            connection.execute(
                """
                DELETE FROM brawliprout_email_verifications
                WHERE token_hash = ? OR (context_hash = ? AND purpose = ? AND context_expires_at IS NOT NULL)
                """,
                (token_hash, context_hash, PURPOSE),
            )
            return RegistrationCompletion(session_token=accounts._add_session(connection, created.lastrowid))

    def cleanup_expired(self) -> int:
        load_email_code_secret()
        with _transaction(self._path) as connection:
            return _cleanup(connection, int(self._clock()))
