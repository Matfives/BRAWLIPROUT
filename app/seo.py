"""Catalogue éditorial fermé. Aucune découverte de tags, lecture d’archives ou collecte."""

import os
from dataclasses import dataclass
from xml.etree import ElementTree as ET

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response

from app.brand import DOMAIN, NAME, Brand


@dataclass(frozen=True)
class Page:
    label: str
    title: str
    description: str
    guide: str = ""


PUBLIC_PAGES = {
    "/": Page("Accueil", f"{NAME} – Tracker Brawl Stars gratuit | Stats, trophées et classé",
              "Suis ta progression sur Brawl Stars avec un tracker gratuit. Compare trophées, prestige, ELO et statistiques par brawler, puis partage ton bilan de la semaine."),
    "/clubs": Page("Clubs", f"Suivi de club Brawl Stars – Membres et trophées | {NAME}",
                   "Recherche un club par tag, consulte ses membres et découvre comment suivre les variations de trophées et les changements de composition."),
    "/recaps": Page("Bilans hebdomadaires", f"Récapitulatif hebdomadaire Brawl Stars | {NAME}",
                    "Choisis une semaine et retrouve ton bilan de trophées, de Classé ou de club. Télécharge une carte PNG à partager à partir des relevés disponibles."),
    "/guides/trophees": Page("Trophées et prestige", f"Suivre ses trophées et son prestige Brawl Stars | {NAME}",
                             "Lis ta courbe de trophées, distingue les gains en partie de la progression du compte et repère les effets d’un changement de saison.", "trophees"),
    "/guides/classe": Page("Classé et ELO", f"Statistiques du Classé Brawl Stars et suivi ELO | {NAME}",
                          "Compare ton rang, tes relevés ELO et tes résultats classés par mode, brawler ou coéquipier sans confondre points et victoires.", "classe"),
    "/guides/brawlers": Page("Brawlers", f"Winrate et statistiques par brawler Brawl Stars | {NAME}",
                            "Lis le taux de victoire de tes brawlers et compare leurs performances sur une même carte. Comprends les résultats inconnus et les petits échantillons.", "brawlers"),
    "/guides/modes-et-cartes": Page("Modes et cartes", f"Stats Brawl Stars par mode et par carte | {NAME}",
                                  "Analyse ton historique de parties par mode et par carte pour choisir un brawler. Apprends à interpréter les places en Survivant.", "modes"),
    "/guides/overlay-obs": Page("Overlay OBS", f"Overlay OBS Brawl Stars – Guide du Streaming Studio | {NAME}",
                               "Découvre les overlays de trophées et de Classé pour OBS, les conditions d’accès au Studio et les précautions à prendre avec ta source privée.", "obs"),
}


def public_page(request: Request) -> Page | None:
    if (request.method in ("GET", "HEAD") and not request.scope["query_string"]
            and not getattr(request.state, "account_session", None)):
        return PUBLIC_PAGES.get(request.scope["path"])
    return None


def structured_data(brand: Brand, path: str) -> dict:
    page = PUBLIC_PAGES[path]
    home = brand.url + "/"
    if path == "/":
        return {"@context": "https://schema.org", "@graph": [
            {"@type": "WebSite", "@id": home + "#site", "url": home, "name": brand.name, "inLanguage": "fr"},
            {"@type": "WebApplication", "name": brand.name, "url": home, "inLanguage": "fr",
             "description": page.description, "isAccessibleForFree": True,
             "isPartOf": {"@id": home + "#site"}, "applicationCategory": "GameApplication"},
        ]}
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": PUBLIC_PAGES["/"].label, "item": home},
        {"@type": "ListItem", "position": 2, "name": page.label, "item": brand.url + path},
    ]}


def seo_router(templates):
    router = APIRouter()

    def guide_page(request: Request):
        page = PUBLIC_PAGES[request.scope["path"]]
        return templates.TemplateResponse(request=request, name="guides/page.html", context={"guide": page})

    for path, page in PUBLIC_PAGES.items():
        if page.guide:
            router.add_api_route(path, guide_page, methods=["GET", "HEAD"], name="guide_" + page.guide)

    def sitemap_enabled(request: Request) -> bool:
        # Host ne construit jamais une URL. Il sert uniquement à exclure les autres origines.
        return (os.getenv("BRAWL_SITEMAP_ENABLED") == "1"
                and templates.env.globals["site_brand"].hostname == DOMAIN
                and request.url.hostname == DOMAIN)

    @router.get("/robots.txt")
    def robots(request: Request):
        # Les robots doivent pouvoir lire noindex. Les permissions restent applicatives.
        lines = ["User-agent: *", "Allow: /"]
        if sitemap_enabled(request):
            lines.append(f"Sitemap: https://{DOMAIN}/sitemap.xml")
        return PlainTextResponse("\n".join(lines) + "\n", headers={"Cache-Control": "no-cache"})

    @router.get("/sitemap.xml")
    def sitemap(request: Request):
        if not sitemap_enabled(request):
            raise HTTPException(404, headers={"Cache-Control": "no-store"})
        root = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
        for path in PUBLIC_PAGES:
            ET.SubElement(ET.SubElement(root, "url"), "loc").text = f"https://{DOMAIN}{path}"
        return Response(ET.tostring(root, encoding="utf-8", xml_declaration=True),
                        media_type="application/xml", headers={"Cache-Control": "no-cache"})

    return router
