import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


def secret(name):
    path = os.getenv(name + "_FILE")
    return (Path(path).read_text(encoding="ascii") if path else os.getenv(name, "")).strip()


def guild_ids(value, maximum):
    if not value:
        return ()
    ids = value.split(",")
    if len(ids) > maximum or any(
        len(i) > 20 or not i.isascii() or not i.isdecimal() or not 0 < int(i) < 2**64 for i in ids
    ):
        raise ValueError("Liste de serveurs invalide.")
    return tuple(dict.fromkeys(map(int, ids)))


@dataclass(frozen=True)
class Settings:
    origin: str
    api_token: str = field(repr=False)
    discord_token: str = field(repr=False)
    site: str = "https://bstracker.fr"
    guild: int | None = None
    allowed: tuple[int, ...] = ()
    public_mode: bool = False
    blocked: tuple[int, ...] = ()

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
        test = guild_ids(os.getenv("DISCORD_TEST_GUILD", ""), 1)
        partners = guild_ids(os.getenv("DISCORD_ALLOWED_GUILDS", ""), 10)
        blocked = guild_ids(os.getenv("DISCORD_BLOCKED_GUILDS", ""), 500)
        mode = os.getenv("DISCORD_PUBLIC_MODE", "0")
        if mode not in ("0", "1") or sum((bool(test), bool(partners), mode == "1")) != 1:
            raise ValueError("Choisir un seul mode Discord.")
        if set(test or partners).intersection(blocked):
            raise ValueError("Serveur autorisé et bloqué simultanément.")
        return cls(origin, api, discord, site, test[0] if test else None, test or partners,
                   public_mode=mode == "1", blocked=blocked)
