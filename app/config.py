"""Configuration locale, jamais transmise au navigateur."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"


class ConfigurationError(ValueError):
    pass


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


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    player_tag: str

    @classmethod
    def load(cls) -> "Settings":
        # Relu à chaque actualisation, sans modifier l'environnement du processus.
        try:
            values = dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False)
        except (OSError, UnicodeError):
            raise ConfigurationError(
                "Impossible de lire le fichier .env. Vérifie ses permissions "
                "et enregistre-le en UTF-8."
            ) from None

        token = (os.environ.get("BRAWL_API_TOKEN", values.get("BRAWL_API_TOKEN")) or "").strip()
        tag = (os.environ.get("BRAWL_PLAYER_TAG", values.get("BRAWL_PLAYER_TAG")) or "").strip()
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
        return cls(token=token, player_tag=normalize_tag(tag))
