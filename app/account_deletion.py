"""Vérification et suppression transactionnelle d'un compte Brawliprout."""

import hmac
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import time

from app import accounts, email_verification as codes
from app.account_security import AccountSecurity, EmailDelivery, SecurityError, _Credentials, _session_credentials
from app.admin_access import SCHEMA as ADMIN_SCHEMA
from app.config import ConfigurationError, load_email_code_secret
from app.sqlite_backup import RETIRE_DELETION_CODE

_TABLE = """
    CREATE TABLE IF NOT EXISTS brawliprout_account_deletions (
        account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        session_hash TEXT NOT NULL REFERENCES brawliprout_sessions(token_hash) ON DELETE CASCADE,
        context_hash BLOB UNIQUE NOT NULL,
        account_binding BLOB NOT NULL,
        expires_at INTEGER NOT NULL,
        code_hash BLOB
    )
"""
LAST_ADMIN_MESSAGE = "Attribue les droits administrateur à un autre compte avant de supprimer celui-ci."
_PRIVATE_TABLES = (
    "retention_accounts",
    "brawliprout_sessions", "brawliprout_favorites", "brawliprout_admins", "account_prestige_goals",
    "stream_access", "stream_sessions", "stream_overlays", "account_skin_declarations", "brawliprout_account_email_changes", "brawliprout_account_deletions",
)


@dataclass(frozen=True)
class _DeletionRequest:
    context_hash: bytes = field(repr=False)
    account_binding: bytes = field(repr=False)
    expires_at: int
    code_hash: bytes | None = field(repr=False)
    code_expires_at: int | None = None
    code_state: str | None = None

    def csrf(self, token: str) -> str:
        return codes._mac(token.encode("ascii"), "account-deletion:csrf", self.context_hash.hex()).hex()


@dataclass(frozen=True)
class DeletionState:
    pending: _DeletionRequest | None
    csrf_token: str = field(repr=False)
    blocked: bool


@dataclass(frozen=True)
class DeletedAccount:
    email: str | None = field(repr=False)


def _read_request(connection: sqlite3.Connection, account_id: int, token: str) -> _DeletionRequest | None:
    row = connection.execute(
        """
        SELECT d.context_hash, d.account_binding, d.expires_at, d.code_hash, v.expires_at, v.state
        FROM brawliprout_account_deletions d
        LEFT JOIN brawliprout_email_verifications v
          ON v.token_hash = d.code_hash AND v.context_hash = d.context_hash AND v.purpose = ?
        WHERE d.account_id = ? AND d.session_hash = ?
        """,
        (codes.ACCOUNT_DELETION, account_id, accounts._digest(token)),
    ).fetchone()
    return _DeletionRequest(*row) if row is not None else None


def _last_admin(connection: sqlite3.Connection, account_id: int) -> bool:
    return bool(connection.execute(
        """
        SELECT EXISTS(SELECT 1 FROM brawliprout_admins WHERE account_id = ?)
           AND NOT EXISTS (
               SELECT 1 FROM brawliprout_admins r JOIN brawliprout_accounts a ON a.id = r.account_id
               WHERE r.account_id != ?
           )
        """,
        (account_id, account_id),
    ).fetchone()[0])


def _allow_deletion(connection: sqlite3.Connection, account_id: int) -> None:
    if _last_admin(connection, account_id):
        raise SecurityError(LAST_ADMIN_MESSAGE, 409)


def _require_confirmation(text: str) -> None:
    if text != "SUPPRIMER":
        raise SecurityError("Saisis exactement SUPPRIMER pour confirmer.")


def _erase_account(connection: sqlite3.Connection, current: _Credentials, now: int) -> DeletedAccount:
    account_id = current.account_id
    _allow_deletion(connection, account_id)
    if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise sqlite3.IntegrityError("Suppression sans clés étrangères actives.")

    connection.execute("PRAGMA secure_delete = ON")
    email_key = current.email_key if current.verified_email is not None else None
    connection.execute(
        """
        DELETE FROM brawliprout_email_verifications
        WHERE owner_account_id = ? OR reset_account_id = ?
           OR context_hash = (SELECT context_hash FROM brawliprout_account_email_changes WHERE account_id = ?)
           OR (owner_account_id IS NULL AND email_key = ? AND purpose IN (?, ?))
        """,
        (account_id, account_id, account_id, email_key, codes.REGISTRATION, codes.PASSWORD_RESET),
    )
    from app.stream_policy import retain_usage
    retain_usage(connection, account_id, email_key, now)
    tag = connection.execute("SELECT primary_tag FROM brawliprout_accounts WHERE id=?", (account_id,)).fetchone()[0]
    connection.execute("DELETE FROM brawliprout_accounts WHERE id = ?", (account_id,))
    if tag:
        from app.retention_state import tracking
        tracking(connection, tag, now)

    # Vérifie les tables privées connues même si une ancienne installation avait
    # une définition de clé étrangère différente. Toute erreur annule la suppression.
    tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    for table in _PRIVATE_TABLES:
        if table in tables and connection.execute(
            f"SELECT 1 FROM {table} WHERE account_id = ? LIMIT 1", (account_id,),
        ).fetchone():
            raise sqlite3.IntegrityError("Données de compte encore associées après suppression.")
    return DeletedAccount(current.verified_email)


class AccountDeletion:
    def __init__(self, path: Path, *, clock: Callable[[], float] = time):
        self.security = AccountSecurity(path, clock=clock)

    @contextmanager
    def _transaction(self):
        with self.security._transaction() as (connection, now):
            connection.execute(ADMIN_SCHEMA)
            connection.execute(_TABLE)
            connection.execute(RETIRE_DELETION_CODE)
            connection.execute(
                """
                DELETE FROM brawliprout_account_deletions
                WHERE expires_at <= ? OR session_hash IN (SELECT token_hash FROM brawliprout_sessions WHERE expires_at <= ?)
                """,
                (now, now),
            )
            yield connection, now

    def state(self, token: str) -> DeletionState:
        with self._transaction() as (connection, now):
            current = _session_credentials(connection, token, now)
            blocked = _last_admin(connection, current.account_id)
            pending = _read_request(connection, current.account_id, token)
        if pending is not None:
            try:
                binding = current.binding(load_email_code_secret(), codes.ACCOUNT_DELETION)
            except ConfigurationError:
                binding = b""
            if hmac.compare_digest(binding, pending.account_binding):
                return DeletionState(pending, pending.csrf(token), blocked)
        return DeletionState(None, "", blocked)

    def _prepare_code(
        self, connection: sqlite3.Connection, now: int, secret: bytes, current: _Credentials,
        request: _DeletionRequest, ip: str,
    ) -> EmailDelivery:
        email = current.verified_email
        if email is None:
            raise SecurityError("La demande a expiré. Recommence la suppression.", 409)
        delay = codes._delivery_delay(connection, codes.ACCOUNT_DELETION, now)
        if not delay:
            delay = codes._reserve(
                connection, secret, now, "send", email.casefold(), ip, email_limit=codes.EMAIL_SEND_LIMIT,
                ip_limit=codes.IP_SEND_LIMIT, cooldown=codes.RESEND_SECONDS, account_id=current.account_id,
            )
        if delay:
            raise SecurityError("Attends avant de demander un autre code.", 429, retry_after=delay)
        pending = codes._insert_code(
            connection, secret, now, codes.ACCOUNT_DELETION, request.context_hash, email,
            context_expires_at=request.expires_at, owner_account_id=current.account_id,
        )
        connection.execute(
            "UPDATE brawliprout_account_deletions SET code_hash = ? WHERE account_id = ?",
            (codes._mac(secret, "request", pending.request.token), current.account_id),
        )
        return EmailDelivery(codes.ACCOUNT_DELETION, pending)

    def start(self, token: str, password: str, *, ip: str) -> EmailDelivery:
        secret = load_email_code_secret()
        ip = codes._normalized_ip(ip)
        checked = self.security._reauthenticate(token, password, ip)
        with self._transaction() as (connection, now):
            current = _session_credentials(connection, token, now)
            _allow_deletion(connection, current.account_id)
            if current != checked or current.verified_email is None:
                raise SecurityError("Ton compte a changé. Recommence la suppression.", 409)
            binding = current.binding(secret, codes.ACCOUNT_DELETION)
            prior = connection.execute(
                "SELECT account_binding FROM brawliprout_account_deletions WHERE account_id = ?", (current.account_id,),
            ).fetchone()
            if prior is not None and hmac.compare_digest(prior[0], binding):
                raise SecurityError("Une demande de suppression est déjà en cours pour ce compte.", 409)
            connection.execute("DELETE FROM brawliprout_account_deletions WHERE account_id = ?", (current.account_id,))
            request = _DeletionRequest(secrets.token_bytes(32), binding, now + codes.EMAIL_CONTEXT_SECONDS, None)
            connection.execute(
                """
                INSERT INTO brawliprout_account_deletions
                    (account_id, session_hash, context_hash, account_binding, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (current.account_id, accounts._digest(token), request.context_hash, binding, request.expires_at),
            )
            return self._prepare_code(connection, now, secret, current, request, ip)

    def _pending(
        self, connection: sqlite3.Connection, now: int, secret: bytes, token: str, csrf: str,
    ) -> tuple[_Credentials, _DeletionRequest]:
        current = _session_credentials(connection, token, now)
        pending = _read_request(connection, current.account_id, token)
        if pending is None or not hmac.compare_digest(
            pending.account_binding, current.binding(secret, codes.ACCOUNT_DELETION),
        ):
            raise SecurityError("La demande a expiré. Recommence la suppression.", 409)
        if not csrf.isascii() or not hmac.compare_digest(csrf, pending.csrf(token)):
            raise SecurityError("Ce formulaire a expiré. Recharge la page et réessaie.", 403)
        return current, pending

    def resend(self, token: str, csrf: str, *, ip: str) -> EmailDelivery:
        secret = load_email_code_secret()
        with self._transaction() as (connection, now):
            current, pending = self._pending(connection, now, secret, token, csrf)
            _allow_deletion(connection, current.account_id)
            return self._prepare_code(connection, now, secret, current, pending, codes._normalized_ip(ip))

    def cancel(self, token: str, csrf: str) -> None:
        secret = load_email_code_secret()
        with self._transaction() as (connection, now):
            current, _ = self._pending(connection, now, secret, token, csrf)
            connection.execute("DELETE FROM brawliprout_account_deletions WHERE account_id = ?", (current.account_id,))

    def confirm(self, token: str, csrf: str, code: str, text: str, *, ip: str) -> DeletedAccount:
        _require_confirmation(text)
        secret = load_email_code_secret()
        ip = codes._normalized_ip(ip)
        with self._transaction() as (connection, now):
            current, pending = self._pending(connection, now, secret, token, csrf)
            _allow_deletion(connection, current.account_id)
            if pending.code_hash is None or pending.code_expires_at is None or pending.code_expires_at <= now:
                raise SecurityError("Ce code a expiré. Demande un nouveau code.", 410)
            proof, delay = codes._verify_code(
                connection, secret, now, codes.ACCOUNT_DELETION, pending.code_hash, code, pending.context_hash,
                ip, account_id=current.account_id,
            )
            if proof is not None:
                return _erase_account(connection, current, now)
        if delay:
            raise SecurityError("Trop de tentatives de vérification. Réessaie plus tard.", 429, retry_after=delay)
        raise SecurityError("Le code est incorrect ou n’est plus actif.", 422)

    def confirm_legacy(self, token: str, password: str, text: str, *, ip: str) -> DeletedAccount:
        _require_confirmation(text)
        checked = self.security._reauthenticate(token, password, codes._normalized_ip(ip))
        with self._transaction() as (connection, now):
            current = _session_credentials(connection, token, now)
            if current != checked or current.verified_email is not None:
                raise SecurityError("Ton compte nécessite une confirmation par email.", 409)
            return _erase_account(connection, current, now)
