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
)


class EmailVerificationError(ValueError):
    pass


class EmailCodeRateLimited(EmailVerificationError):
    def __init__(self, retry_after: int):
        super().__init__("Trop de demandes de code. Réessaie plus tard.")
        self.retry_after = retry_after


class EmailCodeDeliveryError(EmailVerificationError):
    pass


class EmailCodeSender(Protocol):
    def send_code(self, email: str, code: str) -> None:
        """Renvoie après acceptation de l'envoi ou lève une exception, sans journaliser le code."""
        ...


@dataclass(frozen=True)
class EmailCodeRequest:
    token: str = field(repr=False)
    expires_at: int


@contextmanager
def _transaction(path: Path):
    with accounts._write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in connection.execute("PRAGMA table_info(brawliprout_accounts)")}
        for column, definition in _EMAIL_COLUMNS:
            if column not in columns:
                connection.execute(f"ALTER TABLE brawliprout_accounts ADD COLUMN {column} {definition}")
        for statement in _EMAIL_SCHEMA:
            connection.execute(statement)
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


def _cleanup(connection: sqlite3.Connection, now: int) -> int:
    connection.execute("DELETE FROM brawliprout_email_rate_events WHERE occurred_at <= ?", (now - WINDOW_SECONDS,))
    return connection.execute("DELETE FROM brawliprout_email_verifications WHERE expires_at <= ?", (now,)).rowcount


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

    def request_code(self, email: str, *, context: str, ip: str) -> EmailCodeRequest:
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
            delay = _reserve(
                connection, secret, now, "send", email_key, ip,
                email_limit=EMAIL_SEND_LIMIT, ip_limit=IP_SEND_LIMIT, cooldown=RESEND_SECONDS,
            )
            if delay:
                raise EmailCodeRateLimited(delay)
            expires_at = now + CODE_SECONDS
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
            connection.execute(
                """
                INSERT INTO brawliprout_email_verifications
                    (token_hash, context_hash, email, email_key, purpose, code_mac, expires_at, state)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (token_hash, context_hash, email, email_key, PURPOSE,
                 _code_mac(secret, token_hash, context_hash, email_key, code), expires_at),
            )

        # Le fournisseur intervient après la réservation et hors du verrou SQLite.
        # Le même chemin est utilisé que l'adresse soit déjà vérifiée ou non.
        try:
            self._sender.send_code(email, code)
        except Exception:
            delivered = False
        else:
            delivered = True
        with _transaction(self._path) as connection:
            updated = connection.execute(
                """
                UPDATE brawliprout_email_verifications SET state = ?
                WHERE token_hash = ? AND state = 'pending' AND expires_at > ?
                """,
                ("sent" if delivered else "retired", token_hash, int(self._clock())),
            ).rowcount
        if not delivered or not updated:
            raise EmailCodeDeliveryError("Envoi du code indisponible. Réessaie plus tard.")
        return EmailCodeRequest(token, expires_at)

    def complete_registration(
        self, token: str, code: str, *, context: str, ip: str, username: str, password: str,
    ) -> str | None:
        """Crée le compte vérifié et sa session après preuve, dans la même transaction."""
        secret = load_email_code_secret()
        if not accounts.valid_token(token) or not accounts.valid_token(context):
            return None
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
                WHERE token_hash = ? AND context_hash = ? AND purpose = ? AND state = 'sent'
                """,
                (token_hash, context_hash, PURPOSE),
            ).fetchone()
            if challenge is None:
                return None
            email, email_key, expected = challenge
            if _reserve(
                connection, secret, now, "check", email_key, ip,
                email_limit=EMAIL_CHECK_LIMIT, ip_limit=IP_CHECK_LIMIT,
            ):
                return None
            if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
                return None
            if not hmac.compare_digest(expected, _code_mac(secret, token_hash, context_hash, email_key, code)):
                return None

            created = connection.execute(
                """
                INSERT INTO brawliprout_accounts
                    (username, username_key, password_hash, email, email_key, email_verified_at)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
                """,
                (username, username.casefold(), accounts.PASSWORDS.hash(password), email, email_key, now),
            )
            if not created.rowcount:
                return None
            connection.execute("DELETE FROM brawliprout_email_verifications WHERE token_hash = ?", (token_hash,))
            return accounts._add_session(connection, created.lastrowid)

    def cleanup_expired(self) -> int:
        load_email_code_secret()
        with _transaction(self._path) as connection:
            return _cleanup(connection, int(self._clock()))
