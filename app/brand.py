"""Identité publique. Les identifiants de stockage et de sécurité restent indépendants."""

import os
from dataclasses import dataclass

from email_validator import EmailNotValidError, validate_email

NAME = "BSTracker"
DOMAIN = "bstracker.fr"
LEGACY_DOMAIN = "brawliprout.fr"
PUBLIC_PAGES = {
    "/": "Tracker gratuit et indépendant de statistiques Brawl Stars. Suis tes trophées, ton rang et tes brawlers.",
    "/clubs": "Recherche un club Brawl Stars et découvre ses membres et sa progression sur BSTracker.",
    "/recaps": "Retrouve tes bilans hebdomadaires Brawl Stars et partage tes progrès en trophées, en Classé ou en club.",
}


@dataclass(frozen=True)
class Brand:
    hostname: str | None
    contact: str | None
    name = NAME
    slogan = "Joue. Analyse. Progresse."
    logo = "/static/brand/logo-96.webp"
    icon = "/static/brand/icon-180.png"
    preview = "/static/brand/preview.jpg"

    @property
    def signature(self) -> str:
        # L'adresse de diffusion OBS reste, elle, relative à son origine.
        return DOMAIN if self.hostname != LEGACY_DOMAIN else f"{NAME} · {LEGACY_DOMAIN}"

    @property
    def url(self) -> str:
        # Les emails sans configuration explicite doivent rester utilisables avant bascule.
        return f"https://{self.hostname or LEGACY_DOMAIN}"


def load_brand() -> Brand:
    # Ne jamais reprendre Host, Forwarded ou une URL fournie par le visiteur.
    host = os.getenv("BRAWL_HOSTNAME", "").strip().lower()
    contact = os.getenv("BRAWL_CONTACT_EMAIL", "").strip()
    if contact:
        try:
            contact = validate_email(contact, check_deliverability=False, allow_smtputf8=False).ascii_email
        except EmailNotValidError:
            contact = None
    return Brand(host if host in (DOMAIN, LEGACY_DOMAIN) else None, contact or None)


def public_description(request) -> str | None:
    if (request.method == "GET" and not request.scope["query_string"]
            and not getattr(request.state, "account_session", None)):
        return PUBLIC_PAGES.get(request.scope["path"])
    return None


site_brand = load_brand()
