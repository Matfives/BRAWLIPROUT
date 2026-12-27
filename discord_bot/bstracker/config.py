import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    origin: str
    api_token: str = field(repr=False)
    discord_token: str = field(repr=False)
    site: str = "https://bstracker.fr"
    guild: int | None = None

    @classmethod
    def load(cls):
        origin = os.getenv("BSTRACKER_API_ORIGIN", "").rstrip("/")
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.path or url.query or url.fragment or url.port == 0):
            raise ValueError("Origine HTTPS interne invalide.")
        site = os.getenv("BSTRACKER_SITE", "https://bstracker.fr").rstrip("/")
        if site not in {"https://bstracker.fr", "https://brawliprout.fr"}:
            raise ValueError("Domaine public invalide.")
        api = os.getenv("BSTRACKER_API_TOKEN", "").strip()
        discord = os.getenv("DISCORD_TOKEN", "").strip()
        if not api or not discord or api == discord:
            raise ValueError("Deux jetons distincts sont requis.")
        guild = os.getenv("DISCORD_TEST_GUILD")
        if guild and (not guild.isdecimal() or int(guild) <= 0):
            raise ValueError("Serveur de recette invalide.")
        return cls(origin, api, discord, site, int(guild) if guild else None)
