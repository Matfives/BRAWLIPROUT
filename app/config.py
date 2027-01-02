"""Configuration locale, jamais transmise au navigateur."""

import logging
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from math import isfinite
from pathlib import Path

from dotenv import dotenv_values

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
DEFAULT_COLLECT_INTERVAL_SECONDS = 900.0


class ConfigurationError(ValueError):
    pass


def _read_local_env() -> dict[str, str | None]:
    try:
        return dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False)
    except (OSError, UnicodeError):
        raise ConfigurationError(
            "Impossible de lire le fichier .env. Vérifie ses permissions "
            "et enregistre-le en UTF-8."
        ) from None


def load_database_path() -> Path:
    """Résout le chemin SQLite au démarrage, à partir de la racine du dépôt."""
    raw = os.environ.get("BRAWL_DB_PATH")
    if raw is None:
        try:
            raw = _read_local_env().get("BRAWL_DB_PATH")
        except ConfigurationError:
            pass
    value = (raw or "").strip()
    return ROOT_DIR / (Path(value).expanduser() if value else "battles.sqlite3")


def load_collect_interval() -> float:
    try:
        values = _read_local_env()
    except ConfigurationError:
        return DEFAULT_COLLECT_INTERVAL_SECONDS

    raw = (os.environ.get("BRAWL_COLLECT_INTERVAL_SECONDS", values.get("BRAWL_COLLECT_INTERVAL_SECONDS")) or "").strip()
    if not raw:
        return DEFAULT_COLLECT_INTERVAL_SECONDS
    try:
        seconds = float(raw)
    except ValueError:
        pass
    else:
        if isfinite(seconds) and seconds > 0:
            return seconds

    logging.getLogger("uvicorn.error").warning(
        "BRAWL_COLLECT_INTERVAL_SECONDS invalide. Intervalle par défaut utilisé (%g s).",
        DEFAULT_COLLECT_INTERVAL_SECONDS,
    )
    return DEFAULT_COLLECT_INTERVAL_SECONDS


def map_center_auto_enabled() -> bool:
    return _feature_flag("BRAWL_MAP_CENTER_AUTO_ENABLED")


def map_center_history_enabled() -> bool:
    return _feature_flag("BRAWL_MAP_CENTER_HISTORY_ENABLED")


def ranked_v3_enabled() -> bool:
    return _feature_flag("BRAWL_RANKED_V3_ENABLED")


def community_meta_enabled() -> bool:
    return _feature_flag("BRAWL_COMMUNITY_META_ENABLED")


def _feature_flag(name):
    raw = os.environ.get(name)
    if raw is None:
        try:
            raw = _read_local_env().get(name)
        except ConfigurationError:
            return False
    return (raw or "").strip().casefold() in {"1", "true", "yes", "on"}


def local_dashboard_enabled() -> bool:
    raw = os.environ.get("BRAWL_LOCAL_DASHBOARD_ENABLED")
    if raw is None:
        try:
            raw = _read_local_env().get("BRAWL_LOCAL_DASHBOARD_ENABLED")
        except ConfigurationError:
            return False
    return raw is None or raw.strip().casefold() in {"1", "true", "yes", "on"}


def force_secure_cookies() -> bool:
    raw = os.environ.get("BRAWL_SECURE_COOKIES")
    if raw is None:
        try:
            raw = _read_local_env().get("BRAWL_SECURE_COOKIES")
        except ConfigurationError:
            return True
    return (raw or "").strip().casefold() in {"1", "true", "yes", "on"}


def load_email_code_secret() -> bytes:
    raw = os.environ.get("BRAWL_EMAIL_CODE_SECRET", "")
    if re.fullmatch(r"[a-fA-F0-9]{64}", raw):
        secret = bytes.fromhex(raw)
        if len(set(secret)) > 1:
            return secret
    raise ConfigurationError("BRAWL_EMAIL_CODE_SECRET doit contenir 32 octets aléatoires encodés en hexadécimal.")


def normalize_tag(value: str) -> str:
    tag = value.strip().upper()
    if not tag.startswith("#"):
        tag = "#" + tag
    if not re.fullmatch(r"#[A-Z0-9]+", tag):
        raise ConfigurationError(
            "BRAWL_PLAYER_TAG est invalide. Copie ton tag de joueur, "
            "avec ou sans #, sans espace à l’intérieur."
        )
    return tag


@lru_cache(maxsize=1)
def _withdrawals(raw: str) -> frozenset[str]:
    # Liste opérationnelle indépendante des instantanés SQLite. Ne jamais journaliser son contenu.
    return frozenset(normalize_tag(value) for value in raw.split(",")) if raw.strip() else frozenset()


def withdrawn(tag: str | None) -> bool:
    blocked = _withdrawals(os.environ.get("BRAWL_WITHDRAWN_TAGS", ""))
    return bool(tag and blocked and normalize_tag(tag) in blocked)


def _configured_tag(values: dict[str, str | None]) -> str:
    return (os.environ.get("BRAWL_PLAYER_TAG", values.get("BRAWL_PLAYER_TAG")) or "").strip()


def _configured_token(values: dict[str, str | None]) -> str:
    return (os.environ.get("BRAWL_API_TOKEN", values.get("BRAWL_API_TOKEN")) or "").strip()


def _validate_token(token: str) -> None:
    if token == "votre_token_api_ici":
        raise ConfigurationError(
            "Remplace la valeur fictive de BRAWL_API_TOKEN dans .env "
            "par ton jeton du portail officiel Brawl Stars."
        )
    if any(character.isspace() for character in token):
        raise ConfigurationError(
            "BRAWL_API_TOKEN est invalide. Copie uniquement le jeton, "
            "sans le préfixe Bearer ni espace."
        )


def load_automatic_config() -> tuple[str, str | None]:
    """Charge le jeton et le tag historique facultatif pour un cycle."""
    values = _read_local_env()
    token = _configured_token(values)
    if not token:
        raise ConfigurationError("Renseigne BRAWL_API_TOKEN dans le fichier .env à la racine du dépôt.")
    _validate_token(token)
    tag = _configured_tag(values)
    if tag:
        try:
            return token, normalize_tag(tag)
        except ConfigurationError:
            logging.getLogger("uvicorn.error").warning(
                "BRAWL_PLAYER_TAG est invalide. La collecte des profils principaux continue."
            )
    return token, None


def load_player_tag() -> str:
    """Lit le tag pour les vues qui accèdent uniquement à l'archive locale."""
    tag = _configured_tag(_read_local_env())
    if not tag:
        raise ConfigurationError("Renseigne BRAWL_PLAYER_TAG dans le fichier .env à la racine du dépôt.")
    return normalize_tag(tag)


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    player_tag: str

    @classmethod
    def load(cls, *, player_tag: str | None = None) -> "Settings":
        # Relu à chaque collecte, sans modifier l'environnement du processus.
        values = _read_local_env()

        token = _configured_token(values)
        tag = _configured_tag(values) if player_tag is None else player_tag
        missing = [
            name for name, value in (("BRAWL_API_TOKEN", token), ("BRAWL_PLAYER_TAG", tag))
            if not value
        ]
        if missing:
            raise ConfigurationError(
                "Configuration manquante : renseigne " + " et ".join(missing)
                + " dans le fichier .env à la racine du dépôt. "
                "Tu peux partir de .env.example."
            )
        _validate_token(token)
        return cls(token=token, player_tag=normalize_tag(tag))
