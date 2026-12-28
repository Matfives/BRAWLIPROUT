import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


def secret(name):
    path = os.getenv(name + "_FILE")
    return (Path(path).read_text(encoding="ascii") if path else os.getenv(name, "")).strip()


@dataclass(frozen=True)
class Settings:
    origin: str
    api_token: str = field(repr=False)
    discord_token: str = field(repr=False)
    site: str = "https://bstracker.fr"
    guild: int | None = None
    allowed: tuple[int, ...] = ()

    @classmethod
    def load(cls):
        origin = os.getenv("BSTRACKER_API_ORIGIN", "").rstrip("/")
        url = urlsplit(origin)
        private = origin == "http://app:8000" and os.getenv("BSTRACKER_PRIVATE_DOCKER") == "1"
        if ((url.scheme != "https" and not private) or not url.hostname or url.username is not None
                or url.path or url.query or url.fragment or url.port == 0):
            raise ValueError("Origine HTTPS interne invalide.")
        site = os.getenv("BSTRACKER_SITE", "https://bstracker.fr").rstrip("/")
        if site not in {"https://bstracker.fr", "https://brawliprout.fr"}:
            raise ValueError("Domaine public invalide.")
        api = secret("BSTRACKER_API_TOKEN")
        discord = secret("DISCORD_TOKEN")
        if len(api) < 32 or not api.isascii() or not api.isprintable() or not discord or api == discord:
            raise ValueError("Deux jetons distincts sont requis.")
        guild = os.getenv("DISCORD_TEST_GUILD")
        partners = os.getenv("DISCORD_ALLOWED_GUILDS", "")
        ids = (guild or partners).split(",")
        if (guild and partners) or len(ids) > 10 or any(
            not i.isascii() or not i.isdecimal() or not 0 < int(i) < 2**64 for i in ids
        ):
            raise ValueError("Indique un serveur de recette ou une liste de serveurs valide.")
        return cls(origin, api, discord, site, int(guild) if guild else None, tuple(dict.fromkeys(map(int, ids))))
