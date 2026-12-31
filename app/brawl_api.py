"""Client des profils, journaux et clubs Supercell."""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import isfinite
from time import monotonic
from urllib.parse import quote

import httpx

from app.config import ConfigurationError, Settings, normalize_tag

API_BASE_URL = "https://api.brawlstars.com/v1/"


def _retry_after_seconds(value: str | None) -> float | None:
    if value is None:
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        seconds = float(value)
        return seconds if isfinite(seconds) else None
    try:
        retry_date = parsedate_to_datetime(value)
    except (ValueError, OverflowError):
        return None
    if retry_date.tzinfo is None:
        retry_date = retry_date.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_date - datetime.now(timezone.utc)).total_seconds())


class BrawlAPIError(Exception):
    """Message public maîtrisé, sans corps d'erreur ni en-têtes de l'API."""

    def __init__(
        self, message: str, *, status_code: int | None = None, retry_after: float | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class BrawlClient:
    def __init__(self, client: httpx.AsyncClient, settings: Settings, observe=None):
        self.client = client
        self.settings = settings
        self.player_path = "players/" + quote(settings.player_tag, safe="")
        self.observe = observe

    async def _get(self, path: str) -> dict:
        started = monotonic()
        endpoint = "battlelog" if path.endswith("/battlelog") else "profil"
        if path.startswith("rankings/"):
            endpoint = "classement clubs"
        if path.startswith("clubs/"):
            endpoint = "club"
        try:
            response = await self.client.get(
                API_BASE_URL + path,
                headers={"Authorization": f"Bearer {self.settings.token}"},
                timeout=httpx.Timeout(10.0, connect=5.0),
                follow_redirects=False,
            )
        except httpx.TimeoutException:
            if self.observe:
                self.observe(endpoint, None, monotonic() - started)
            raise BrawlAPIError(
                "L’API Brawl Stars met trop de temps à répondre. Réessaie dans un instant."
            ) from None
        except httpx.RequestError:
            if self.observe:
                self.observe(endpoint, None, monotonic() - started)
            raise BrawlAPIError(
                "L’API Brawl Stars est injoignable. Vérifie ta connexion puis réessaie."
            ) from None

        if self.observe:
            self.observe(endpoint, response.status_code, monotonic() - started)
        if response.status_code in (401, 403):
            raise BrawlAPIError(
                "Accès refusé par l’API Brawl Stars : vérifie ton jeton "
                "BRAWL_API_TOKEN et l’adresse IP publique autorisée sur "
                "developer.brawlstars.com. L’IP à autoriser est celle de ta "
                "connexion Internet, pas 127.0.0.1."
            )
        if response.status_code == 404 and endpoint == "club":
            raise BrawlAPIError("Club introuvable. Vérifie son tag.", status_code=404)
        if response.status_code == 404:
            raise BrawlAPIError(
                "Joueur introuvable. Vérifie le tag affiché sur son profil Brawl Stars.", status_code=404,
            )
        if response.status_code == 429:
            raise BrawlAPIError(
                "Trop de requêtes vers l’API Brawl Stars. Attends un peu avant d’actualiser.",
                status_code=429, retry_after=_retry_after_seconds(response.headers.get("Retry-After")),
            )
        if response.status_code >= 500:
            raise BrawlAPIError(
                "L’API Brawl Stars est temporairement indisponible ou en maintenance. "
                "Réessaie plus tard."
            )
        if response.status_code != 200:
            raise BrawlAPIError(
                "L’API Brawl Stars n’a pas pu traiter la demande. "
                "Vérifie ton tag et réessaie plus tard."
            )
        try:
            data = response.json()
        except ValueError:
            raise BrawlAPIError(
                "L’API Brawl Stars a renvoyé une réponse illisible. Réessaie plus tard."
            ) from None
        if not isinstance(data, dict):
            raise BrawlAPIError(
                "L’API Brawl Stars a renvoyé une réponse inattendue. Réessaie plus tard."
            )
        return data

    async def club(self) -> dict:
        return await self._get("clubs/" + quote(self.settings.player_tag, safe=""))

    async def profile(self) -> dict:
        data = await self._get(self.player_path)
        tag = data.get("tag")
        if not isinstance(tag, str):
            raise BrawlAPIError("Le profil renvoyé par l’API est incomplet. Réessaie plus tard.")
        try:
            returned_tag = normalize_tag(tag)
        except ConfigurationError:
            raise BrawlAPIError("Le profil renvoyé par l’API contient un tag invalide.") from None
        if returned_tag != self.settings.player_tag:
            raise BrawlAPIError("Le profil renvoyé par l’API ne correspond pas au tag demandé.")
        return data

    async def battlelog(self) -> list:
        data = await self._get(self.player_path + "/battlelog")
        if not isinstance(data.get("items"), list):
            raise BrawlAPIError("Le journal renvoyé par l’API est incomplet. Réessaie plus tard.")
        return data["items"]
