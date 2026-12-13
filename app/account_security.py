"""Vérification et transactions des paramètres de sécurité d'un compte."""

import hmac
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import time

from argon2.exceptions import InvalidHashError, VerificationError

from app import accounts, email_verification as codes
from app.config import ConfigurationError, load_email_code_secret

EMAIL_ADD = "account_email_add"
EMAIL_OLD = "account_email_old"
EMAIL_NEW = "account_email_new"
_CHANGE_TABLE = """
    CREATE TABLE IF NOT EXISTS brawliprout_account_email_changes (
        account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        session_hash TEXT NOT NULL REFERENCES brawliprout_sessions(token_hash) ON DELETE CASCADE,
        context_hash BLOB UNIQUE NOT NULL,
        account_binding BLOB NOT NULL,
        new_email TEXT NOT NULL,
        purpose TEXT NOT NULL CHECK (purpose IN ('account_email_add', 'account_email_old', 'account_email_new')),
        expires_at INTEGER NOT NULL,
        code_hash BLOB
    )
"""


class SecurityError(ValueError):
    def __init__(self, message: str, status: int = 400, *, retry_after: int = 0):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class SessionExpired(SecurityError):
    def __init__(self):
        super().__init__("Ta session a expiré. Reconnecte-toi.", 401)


@dataclass(frozen=True)
class _Credentials:
    account_id: int
    password_hash: str = field(repr=False)
    email: str | None = field(repr=False)
    email_key: str | None = field(repr=False)
    verified_at: int | None

    @property
    def verified_email(self) -> str | None:
        return self.email if self.verified_at is not None else None

    def binding(self, secret: bytes, purpose: str = "account-email-change") -> bytes:
        return codes._mac(
            secret, purpose, str(self.account_id), self.password_hash,
            self.email or "", self.email_key or "", str(self.verified_at),
        )


@dataclass(frozen=True)
class _EmailChange:
    context_hash: bytes = field(repr=False)
    account_binding: bytes = field(repr=False)
    new_email: str = field(repr=False)
    purpose: str
    expires_at: int
    code_hash: bytes | None = field(repr=False)
    code_expires_at: int | None = None
    state: str | None = None

    def csrf(self, token: str) -> str:
        return codes._mac(token.encode("ascii"), "account-email:csrf", self.context_hash.hex(), self.purpose).hex()


@dataclass(frozen=True)
class SecuritySettings:
    email: str | None = field(repr=False)
    change: _EmailChange | None
    change_csrf: str = field(repr=False)


@dataclass(frozen=True)
class EmailDelivery:
    purpose: str
    pending: codes.PendingEmailCode


@dataclass(frozen=True)
class SecurityUpdate:
    notice: str
    session_token: str | None = field(default=None, repr=False)
    recipients: tuple[str, ...] = field(default=(), repr=False)


def _session_credentials(connection: sqlite3.Connection, token: str, now: int) -> _Credentials:
    row = connection.execute(
        """
        SELECT a.id, a.password_hash, a.email, a.email_key, a.email_verified_at
        FROM brawliprout_sessions s JOIN brawliprout_accounts a ON a.id = s.account_id
        WHERE s.token_hash = ? AND s.expires_at > ?
        """,
        (accounts._digest(token), now),
    ).fetchone()
    if row is None:
        raise SessionExpired()
    return _Credentials(*row)


def _read_change(connection: sqlite3.Connection, account_id: int, token: str) -> _EmailChange | None:
    row = connection.execute(
        """
        SELECT c.context_hash, c.account_binding, c.new_email, c.purpose, c.expires_at, c.code_hash,
               v.expires_at, v.state
        FROM brawliprout_account_email_changes c
        LEFT JOIN brawliprout_email_verifications v
          ON v.token_hash = c.code_hash AND v.context_hash = c.context_hash AND v.purpose = c.purpose
        WHERE c.account_id = ? AND c.session_hash = ?
        """,
        (account_id, accounts._digest(token)),
    ).fetchone()
    return _EmailChange(*row) if row is not None else None


def _discard_change(connection: sqlite3.Connection, account_id: int) -> None:
    connection.execute(
        """
        UPDATE brawliprout_email_verifications SET state = 'retired', owner_account_id = coalesce(owner_account_id, ?)
        WHERE context_hash = (SELECT context_hash FROM brawliprout_account_email_changes WHERE account_id = ?)
        """,
        (account_id, account_id),
    )
    connection.execute("DELETE FROM brawliprout_account_email_changes WHERE account_id = ?", (account_id,))


def _available_address(connection: sqlite3.Connection, email_key: str, credentials: _Credentials) -> None:
    if credentials.verified_email is not None and email_key == credentials.email_key:
        raise SecurityError("Choisis une adresse différente de l’adresse actuelle.")
    if connection.execute(
        "SELECT 1 FROM brawliprout_accounts WHERE email_key = ? AND email_verified_at IS NOT NULL AND id != ?",
        (email_key, credentials.account_id),
    ).fetchone():
        raise SecurityError("Cette adresse email est déjà utilisée.", 409)


class AccountSecurity:
    def __init__(self, path: Path, *, clock: Callable[[], float] = time):
        self.path = path
        self.clock = clock

    @contextmanager
    def _transaction(self):
        with codes._transaction(self.path) as connection:
            now = int(self.clock())
            connection.execute(_CHANGE_TABLE)
            codes._cleanup(connection, now)
            connection.execute(
                """
                DELETE FROM brawliprout_account_email_changes
                WHERE expires_at <= ? OR session_hash IN (
                    SELECT token_hash FROM brawliprout_sessions WHERE expires_at <= ?
                )
                """,
                (now, now),
            )
            yield connection, now

    def settings(self, token: str) -> SecuritySettings:
        with self._transaction() as (connection, now):
            credentials = _session_credentials(connection, token, now)
            change = _read_change(connection, credentials.account_id, token)
        if change is not None:
            try:
                matches = hmac.compare_digest(change.account_binding, credentials.binding(load_email_code_secret()))
            except ConfigurationError:
                matches = False
            if matches:
                return SecuritySettings(credentials.verified_email, change, change.csrf(token))
        return SecuritySettings(credentials.verified_email, None, "")

    def _reauthenticate(self, token: str, password: str, ip: str) -> _Credentials:
        with self._transaction() as (connection, now):
            credentials = _session_credentials(connection, token, now)
            delay = accounts._reserve_attempts(
                connection, {f"securite:compte:{credentials.account_id}": 5, f"securite:ip:{ip}": 20}, now,
            )
        if delay:
            raise SecurityError("Trop de tentatives de mot de passe. Réessaie plus tard.", 429, retry_after=delay)
        try:
            if 1 <= len(password) <= accounts.PASSWORD_MAX and accounts.PASSWORDS.verify(credentials.password_hash, password):
                return credentials
        except (VerificationError, InvalidHashError):
            pass
        raise SecurityError("Le mot de passe actuel est incorrect.", 403)

    def _prepare_code(
        self, connection: sqlite3.Connection, secret: bytes, now: int, credentials: _Credentials,
        change: _EmailChange, ip: str,
    ) -> EmailDelivery:
        delay = codes._delivery_delay(connection, change.purpose, now)
        if delay:
            raise SecurityError("L’envoi est momentanément limité. Réessaie plus tard.", 429, retry_after=delay)
        email = credentials.verified_email if change.purpose == EMAIL_OLD else change.new_email
        if email is None:
            raise SecurityError("La demande a expiré. Recommence la modification.", 409)
        delay = codes._reserve(
            connection, secret, now, "send", email.casefold(), ip, email_limit=codes.EMAIL_SEND_LIMIT,
            ip_limit=codes.IP_SEND_LIMIT, cooldown=codes.RESEND_SECONDS, account_id=credentials.account_id,
        )
        if delay:
            raise SecurityError("Attends avant de demander un autre code.", 429, retry_after=delay)
        pending = codes._insert_code(
            connection, secret, now, change.purpose, change.context_hash, email, context_expires_at=change.expires_at,
            owner_account_id=credentials.account_id,
        )
        connection.execute(
            "UPDATE brawliprout_account_email_changes SET code_hash = ? WHERE account_id = ?",
            (codes._mac(secret, "request", pending.request.token), credentials.account_id),
        )
        return EmailDelivery(change.purpose, pending)

    def start_email(self, token: str, email: str, password: str, *, ip: str) -> EmailDelivery:
        secret = load_email_code_secret()
        email = codes.normalize_email(email)
        ip = codes._normalized_ip(ip)
        checked = self._reauthenticate(token, password, ip)
        with self._transaction() as (connection, now):
            current = _session_credentials(connection, token, now)
            if current != checked:
                raise SecurityError("Ton compte a changé. Recommence la modification.", 409)
            _available_address(connection, email.casefold(), current)
            binding = current.binding(secret)
            existing = connection.execute(
                "SELECT account_binding FROM brawliprout_account_email_changes WHERE account_id = ?",
                (current.account_id,),
            ).fetchone()
            if existing is not None:
                if hmac.compare_digest(existing[0], binding):
                    raise SecurityError("Une modification d’adresse est déjà en cours pour ce compte.", 409)
                _discard_change(connection, current.account_id)
            change = _EmailChange(
                secrets.token_bytes(32), binding, email, EMAIL_OLD if current.verified_email else EMAIL_ADD,
                now + codes.EMAIL_CONTEXT_SECONDS, None,
            )
            connection.execute(
                """
                INSERT INTO brawliprout_account_email_changes
                    (account_id, session_hash, context_hash, account_binding, new_email, purpose, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (current.account_id, accounts._digest(token), change.context_hash, binding, email,
                 change.purpose, change.expires_at),
            )
            return self._prepare_code(connection, secret, now, current, change, ip)

    def _pending(
        self, connection: sqlite3.Connection, secret: bytes, now: int, token: str, csrf: str,
    ) -> tuple[_Credentials, _EmailChange]:
        current = _session_credentials(connection, token, now)
        change = _read_change(connection, current.account_id, token)
        if change is None or not hmac.compare_digest(change.account_binding, current.binding(secret)):
            raise SecurityError("La demande a expiré. Recommence la modification.", 409)
        if not csrf.isascii() or not hmac.compare_digest(csrf, change.csrf(token)):
            raise SecurityError("Ce formulaire a expiré. Recharge la page et réessaie.", 403)
        return current, change

    def send_again(self, token: str, csrf: str, *, ip: str) -> EmailDelivery:
        secret = load_email_code_secret()
        ip = codes._normalized_ip(ip)
        with self._transaction() as (connection, now):
            current, change = self._pending(connection, secret, now, token, csrf)
            return self._prepare_code(connection, secret, now, current, change, ip)

    def deliver(self, delivery: EmailDelivery, send: Callable[[str, str], None]) -> None:
        pending = delivery.pending
        delivered, delay = codes._send_code(send, pending.email, pending.code)
        updated, delay = codes._record_delivery(
            self.path, delivery.purpose, pending.request.token, delivered, delay, clock=self.clock,
        )
        if delay:
            raise SecurityError("L’envoi est momentanément limité. Réessaie plus tard.", 429, retry_after=delay)
        if not delivered:
            raise SecurityError("L’envoi du code a échoué. Utilise le renvoi pour réessayer.", 503)
        if not updated:
            raise SecurityError("Ce code n’est plus actif. Vérifie la demande en cours.", 409)

    def cancel_email(self, token: str, csrf: str) -> None:
        secret = load_email_code_secret()
        with self._transaction() as (connection, now):
            current, _ = self._pending(connection, secret, now, token, csrf)
            _discard_change(connection, current.account_id)

    def confirm_email(
        self, token: str, csrf: str, code: str, *, ip: str, device: accounts.SessionDevice | None = None,
    ) -> SecurityUpdate:
        secret = load_email_code_secret()
        ip = codes._normalized_ip(ip)
        with self._transaction() as (connection, now):
            current, change = self._pending(connection, secret, now, token, csrf)
            if change.code_expires_at is None or change.code_expires_at <= now or change.code_hash is None:
                raise SecurityError("Ce code a expiré. Demande un nouveau code.", 410)
            email_key = change.new_email.casefold()
            _available_address(connection, email_key, current)
            proof, delay = codes._verify_code(
                connection, secret, now, change.purpose, change.code_hash, code, change.context_hash, ip,
                account_id=current.account_id,
            )
            if proof is not None:
                if change.purpose == EMAIL_OLD:
                    connection.execute(
                        "UPDATE brawliprout_email_verifications SET state = 'retired' WHERE token_hash = ?", (change.code_hash,),
                    )
                    connection.execute(
                        "UPDATE brawliprout_account_email_changes SET purpose = ?, code_hash = NULL WHERE account_id = ?",
                        (EMAIL_NEW, current.account_id),
                    )
                    return SecurityUpdate("ancienne-adresse-confirmee")
                connection.execute(
                    "UPDATE brawliprout_accounts SET email = ?, email_key = ?, email_verified_at = ? WHERE id = ?",
                    (change.new_email, email_key, now, current.account_id),
                )
                _discard_change(connection, current.account_id)
                previous_key = current.email_key if current.verified_email is not None else None
                codes._revoke_password_resets(connection, current.account_id, previous_key, email_key)
                session = accounts._rotate_session(connection, current.account_id, device)
                if current.verified_email is not None:
                    return SecurityUpdate("email-modifie", session, (current.verified_email, change.new_email))
                return SecurityUpdate("email-ajoute", session)
        if delay:
            raise SecurityError("Trop de tentatives de vérification. Réessaie plus tard.", 429, retry_after=delay)
        raise SecurityError("Le code est incorrect ou n’est plus actif.", 422)

    def change_password(
        self, token: str, current_password: str, password: str, *, ip: str, device: accounts.SessionDevice | None = None,
    ) -> SecurityUpdate:
        accounts.validate_password(password)
        checked = self._reauthenticate(token, current_password, codes._normalized_ip(ip))
        if password == current_password:
            raise SecurityError("Choisis un nouveau mot de passe différent de l’actuel.")
        password_hash = accounts.PASSWORDS.hash(password)
        with self._transaction() as (connection, now):
            current = _session_credentials(connection, token, now)
            if current != checked:
                raise SecurityError("Ton compte a changé. Recommence la modification.", 409)
            connection.execute(
                "UPDATE brawliprout_accounts SET password_hash = ? WHERE id = ?", (password_hash, current.account_id),
            )
            _discard_change(connection, current.account_id)
            email_key = current.email_key if current.verified_email is not None else None
            codes._revoke_password_resets(connection, current.account_id, email_key)
            session = accounts._rotate_session(connection, current.account_id, device)
            return SecurityUpdate("mot-de-passe-modifie", session, (current.verified_email,) if current.verified_email else ())
