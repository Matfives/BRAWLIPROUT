"""Comptes Brawliprout et sessions dans la base locale."""

import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from time import time
from unicodedata import normalize

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import normalize_tag

SESSION_SECONDS = 7 * 24 * 60 * 60
ATTEMPT_WINDOW_SECONDS = 15 * 60
PASSWORD_MIN, PASSWORD_MAX = 12, 128
PASSWORDS = PasswordHasher()  # Argon2id, profil RFC 9106 faible mémoire.
SCHEMA = """
    CREATE TABLE IF NOT EXISTS brawliprout_accounts (
        id INTEGER PRIMARY KEY,
        username TEXT NOT NULL,
        username_key TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        primary_tag TEXT,
        primary_name TEXT
    );
    CREATE TABLE IF NOT EXISTS brawliprout_sessions (
        token_hash TEXT PRIMARY KEY NOT NULL,
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        expires_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS brawliprout_sessions_expiry ON brawliprout_sessions(expires_at);
    CREATE TABLE IF NOT EXISTS brawliprout_attempt_limits (
        subject TEXT PRIMARY KEY NOT NULL,
        attempts INTEGER NOT NULL,
        expires_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS brawliprout_attempts_expiry ON brawliprout_attempt_limits(expires_at);
    CREATE TABLE IF NOT EXISTS brawliprout_favorites (
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        player_tag TEXT NOT NULL,
        player_name TEXT NOT NULL,
        PRIMARY KEY (account_id, player_tag)
    );
"""


class AccountError(ValueError):
    pass


@dataclass(frozen=True)
class Account:
    id: int
    username: str
    primary_tag: str | None
    primary_name: str | None


@dataclass(frozen=True)
class FavoritePlayer:
    tag: str
    name: str


def new_token() -> str:
    return token_urlsafe(32)


def valid_token(token: str) -> bool:
    return re.fullmatch(r"[a-zA-Z0-9_-]{43}", token) is not None


def _digest(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def _username(value: str) -> str:
    return normalize("NFKC", value).strip()


@contextmanager
def _write_accounts(path: Path):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        yield connection


def _read_accounts(path: Path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def reserve_attempt(path: Path, ip: str, *, username: str | None = None) -> int:
    """Réserve une tentative avant le hachage. Renvoie le délai de reprise, ou zéro."""
    if username is None:
        limits = {f"inscription:ip:{ip}": 10}
    else:
        limits = {f"connexion:ip:{ip}": 20, f"connexion:pseudo:{_username(username).casefold()}": 5}
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        return _reserve_attempts(connection, limits, int(time()))


def _reserve_attempts(connection: sqlite3.Connection, limits: dict[str, int], now: int) -> int:
    subjects = {_digest(subject): limit for subject, limit in limits.items()}
    connection.execute("DELETE FROM brawliprout_attempt_limits WHERE expires_at <= ?", (now,))
    retry_after = 0
    for subject, limit in subjects.items():
        row = connection.execute(
            "SELECT attempts, expires_at FROM brawliprout_attempt_limits WHERE subject = ?", (subject,),
        ).fetchone()
        if row is not None and row[0] >= limit:
            retry_after = max(retry_after, row[1] - now)
    if retry_after:
        return retry_after
    connection.executemany(
        """
        INSERT INTO brawliprout_attempt_limits (subject, attempts, expires_at) VALUES (?, 1, ?)
        ON CONFLICT(subject) DO UPDATE SET attempts = attempts + 1
        """,
        ((subject, now + ATTEMPT_WINDOW_SECONDS) for subject in subjects),
    )
    return 0


def _add_session(connection: sqlite3.Connection, account_id: int) -> str:
    token = new_token()
    now = int(time())
    connection.execute("DELETE FROM brawliprout_sessions WHERE expires_at <= ?", (now,))
    connection.execute(
        "INSERT INTO brawliprout_sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
        (_digest(token), account_id, now + SESSION_SECONDS),
    )
    return token


def _rotate_session(connection: sqlite3.Connection, account_id: int) -> str:
    connection.execute("DELETE FROM brawliprout_sessions WHERE account_id = ?", (account_id,))
    return _add_session(connection, account_id)


def validate_registration(username: str, password: str) -> str:
    username = _username(username)
    if not re.fullmatch(r"[\w.-]{3,32}", username):
        raise AccountError("Choisis un pseudo de 3 à 32 caractères parmi les lettres, chiffres, points, tirets et tirets bas.")
    validate_password(password)
    return username


def validate_password(password: str) -> None:
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise AccountError(f"Choisis un mot de passe de {PASSWORD_MIN} à {PASSWORD_MAX} caractères.")


def create_account(path: Path, username: str, password: str) -> str:
    username = validate_registration(username, password)
    password_hash = PASSWORDS.hash(password)
    with _write_accounts(path) as connection:
        created = connection.execute(
            """
            INSERT INTO brawliprout_accounts (username, username_key, password_hash) VALUES (?, ?, ?)
            ON CONFLICT(username_key) DO NOTHING
            """,
            (username, username.casefold(), password_hash),
        )
        if not created.rowcount:
            raise AccountError("Ce pseudo est déjà utilisé.")
        return _add_session(connection, created.lastrowid)


@cache
def _dummy_hash() -> str:
    return PASSWORDS.hash(new_token())


def authenticate(path: Path, username: str, password: str) -> str | None:
    if not 1 <= len(password) <= PASSWORD_MAX:
        return None
    # La route réserve d'abord une tentative et initialise les tables si besoin.
    with _read_accounts(path) as connection:
        row = connection.execute(
            "SELECT id, password_hash FROM brawliprout_accounts WHERE username_key = ?",
            (_username(username).casefold(),),
        ).fetchone()
    try:
        PASSWORDS.verify(row[1] if row is not None else _dummy_hash(), password)
    except (VerificationError, InvalidHashError):
        return None
    if row is None:
        return None
    account_id, password_hash = row
    fresh_hash = PASSWORDS.hash(password) if PASSWORDS.check_needs_rehash(password_hash) else None
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        # Une réinitialisation peut avoir eu lieu pendant la vérification Argon2id.
        if connection.execute(
            "SELECT 1 FROM brawliprout_accounts WHERE id = ? AND password_hash = ?", (account_id, password_hash),
        ).fetchone() is None:
            return None
        if fresh_hash is not None:
            connection.execute(
                "UPDATE brawliprout_accounts SET password_hash = ? WHERE id = ?", (fresh_hash, account_id),
            )
        return _add_session(connection, account_id)


def read_account(path: Path, token: str) -> Account | None:
    if not valid_token(token) or not path.is_file():
        return None
    try:
        with _read_accounts(path) as connection:
            row = connection.execute(
                """
                SELECT brawliprout_accounts.id, username, primary_tag, primary_name
                FROM brawliprout_sessions JOIN brawliprout_accounts ON account_id = id
                WHERE token_hash = ? AND expires_at > ?
                """,
                (_digest(token), int(time())),
            ).fetchone()
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawliprout_sessions":
            return None
        raise
    return Account(*row) if row is not None else None


def end_session(path: Path, token: str) -> None:
    with _write_accounts(path) as connection:
        connection.execute("DELETE FROM brawliprout_sessions WHERE token_hash = ?", (_digest(token),))


def save_primary_profile(path: Path, token: str, tag: str, name: str) -> bool:
    with _write_accounts(path) as connection:
        updated = connection.execute(
            """
            UPDATE brawliprout_accounts SET primary_tag = ?, primary_name = ?
            WHERE id = (
                SELECT account_id FROM brawliprout_sessions WHERE token_hash = ? AND expires_at > ?
            )
            """,
            (normalize_tag(tag), name, _digest(token), int(time())),
        )
        return updated.rowcount == 1


def read_primary_tags(path: Path) -> set[str]:
    """Lit les profils principaux enregistrés, indépendamment des sessions."""
    if not path.is_file():
        return set()
    try:
        with _read_accounts(path) as connection:
            return {tag for (tag,) in connection.execute(
                "SELECT DISTINCT primary_tag FROM brawliprout_accounts WHERE primary_tag IS NOT NULL"
            )}
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawliprout_accounts":
            return set()
        raise


def read_favorites(path: Path, account_id: int, *, tag: str | None = None) -> list[FavoritePlayer]:
    if not path.is_file():
        return []
    where = "account_id = ?"
    parameters = (account_id,)
    if tag is not None:
        where += " AND player_tag = ?"
        parameters += (normalize_tag(tag),)
    try:
        with _read_accounts(path) as connection:
            rows = connection.execute(
                f"""
                SELECT player_tag, player_name FROM brawliprout_favorites WHERE {where}
                ORDER BY player_name COLLATE NOCASE, player_tag
                """,
                parameters,
            )
            return [FavoritePlayer(*row) for row in rows]
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawliprout_favorites":
            return []
        raise


def set_favorite(path: Path, token: str, tag: str, *, name: str | None) -> bool:
    """Ajoute un favori avec son pseudo observé, ou le retire si name vaut None."""
    player_tag = normalize_tag(tag)
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        session = connection.execute(
            "SELECT account_id FROM brawliprout_sessions WHERE token_hash = ? AND expires_at > ?",
            (_digest(token), int(time())),
        ).fetchone()
        if session is None:
            return False
        key = (session[0], player_tag)
        if name is None:
            connection.execute(
                "DELETE FROM brawliprout_favorites WHERE account_id = ? AND player_tag = ?",
                key,
            )
        else:
            connection.execute(
                """
                INSERT INTO brawliprout_favorites (account_id, player_tag, player_name) VALUES (?, ?, ?)
                ON CONFLICT (account_id, player_tag) DO NOTHING
                """,
                (*key, name),
            )
        return True
