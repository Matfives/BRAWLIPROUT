"""Contrat public SEO. Aucune connexion réseau ni base de production."""

import json
import re
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

import pytest

from app import brand, main
from app.seo import PUBLIC_PAGES
from test_admin_analytics import sign_in


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.meta = {}
        self.headings = []
        self.links = set()
        self.canonicals = []
        self.feed(html)
        self.title = re.search(r"<title>(.*?)</title>", html)[1]
        self.graphs = [json.loads(data) for data in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta" and "content" in values:
            key = values.get("property", values.get("name"))
            assert key not in self.meta
            self.meta[key] = values["content"]
        if tag == "link" and values.get("rel") == "canonical":
            self.canonicals.append(values["href"])
        if tag == "a":
            self.links.add(values.get("href"))
        if re.fullmatch("h[1-6]", tag):
            self.headings.append(int(tag[1]))
        if tag == "img":
            assert "alt" in values


def configure(monkeypatch, hostname, enabled="1"):
    monkeypatch.setenv("BRAWL_HOSTNAME", hostname)
    monkeypatch.setenv("BRAWL_SITEMAP_ENABLED", enabled)
    monkeypatch.setitem(main.templates.env.globals, "site_brand", brand.load_brand())


@pytest.mark.parametrize("domain", [brand.DOMAIN, brand.LEGACY_DOMAIN])
@pytest.mark.parametrize("ux", [True, False])
def test_public_metadata_and_links(client_factory, monkeypatch, domain, ux):
    configure(monkeypatch, domain)
    monkeypatch.setitem(main.templates.env.globals, "ux_v2", ux)
    client, calls = client_factory()
    titles, descriptions = set(), set()
    for path in PUBLIC_PAGES:
        response = client.get(path, headers={"host": "other.invalid"}, follow_redirects=False)
        assert response.status_code == 200 and "x-robots-tag" not in response.headers
        doc = Document(response.text)
        assert doc.headings[0] == 1 and doc.headings.count(1) == 1
        assert all(b <= a + 1 for a, b in zip(doc.headings, doc.headings[1:]))
        url = f"https://{domain}{path}"
        assert doc.canonicals == [url] and doc.meta["og:url"] == url
        assert doc.title == doc.meta["og:title"] == doc.meta["twitter:title"]
        assert "BSTracker" in doc.title and "Brawl Stars" in doc.title
        assert doc.meta["description"] == doc.meta["og:description"] == doc.meta["twitter:description"]
        assert doc.meta["twitter:card"] == "summary_large_image"
        assert doc.meta["og:image"] == doc.meta["twitter:image"] == f"https://{domain}/static/brand/preview.jpg"
        assert "robots" not in doc.meta
        titles.add(doc.title)
        descriptions.add(doc.meta["description"])
        [schema] = doc.graphs
        assert schema["@context"] == "https://schema.org"
        if path == "/":
            assert set(PUBLIC_PAGES) - {"/"} <= doc.links
            site, application = schema["@graph"]
            assert site["@type"] == "WebSite" and site["url"] == url
            assert application["@type"] == "WebApplication" and application["isAccessibleForFree"]
            assert application["isPartOf"]["@id"] == site["@id"]
        else:
            assert schema["@type"] == "BreadcrumbList"
            home, current = schema["itemListElement"]
            assert home["position"] == 1 and home["item"] == f"https://{domain}/"
            assert current["position"] == 2 and current["item"] == url
            assert current["name"] in response.text and "/" in doc.links
        if path.endswith("overlay-obs"):
            assert "comptes autorisés" in response.text and "/overlay#" not in response.text
            assert "studio.js" not in response.text and "csrf_token" not in response.text
    assert len(titles) == len(descriptions) == len(PUBLIC_PAGES)
    assert not calls


@pytest.mark.parametrize("configured,host,flag,active", [
    ("", brand.DOMAIN, "1", False),
    (brand.LEGACY_DOMAIN, brand.LEGACY_DOMAIN, "1", False),
    (brand.DOMAIN, brand.LEGACY_DOMAIN, "1", False),
    (brand.DOMAIN, "bstracker.fr.invalid", "1", False),
    (brand.DOMAIN, brand.DOMAIN, "0", False),
    (brand.DOMAIN, brand.DOMAIN, "true", False),
    (brand.DOMAIN, brand.DOMAIN, "1", True),
])
def test_robots_and_sitemap(monkeypatch, client_factory, configured, host, flag, active):
    configure(monkeypatch, configured, flag)
    client, calls = client_factory()
    client.headers["host"] = host
    robots = client.get("/robots.txt")
    assert robots.status_code == 200 and robots.headers["content-type"].startswith("text/plain")
    assert robots.text.splitlines()[:2] == ["User-agent: *", "Allow: /"]
    assert "Disallow" not in robots.text
    sitemap = client.get("/sitemap.xml", follow_redirects=False)
    assert not calls
    if not active:
        assert sitemap.status_code == 404 and "Sitemap:" not in robots.text
        return
    assert "Sitemap: https://bstracker.fr/sitemap.xml" in robots.text
    assert sitemap.status_code == 200 and sitemap.headers["content-type"] == "application/xml"
    tree = ET.fromstring(sitemap.content)
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    assert tree.tag == ns + "urlset"
    assert all(node.tag == ns + "url" and len(node) == 1 for node in tree)
    urls = [node.findtext(ns + "loc") for node in tree]
    assert urls == ["https://bstracker.fr" + path for path in PUBLIC_PAGES]
    for url in urls:
        assert re.fullmatch(r"https://bstracker\.fr/(clubs|recaps|guides/[a-z-]+)?", url)
        page = client.get(url, follow_redirects=False)
        assert page.status_code == 200 and Document(page.text).canonicals == [url]
        assert "x-robots-tag" not in page.headers
    assert not calls


def test_private_responses_and_variants(client_factory, archive_path, monkeypatch):
    configure(monkeypatch, brand.DOMAIN)
    client, calls = client_factory()
    paths = ["/connexion", "/parametres", "/streaming", "/streaming/sessions", "/admin",
             "/overlay", "/overlay/state", "/recaps?tag=2ABC123", "/clubs/!!",
             "/joueurs/2ABC123/ranked", "/guides/inconnu", "/recaps?type_bilan=secret"]
    for path in paths + [p + "?q=private" for p in PUBLIC_PAGES]:
        assert_excluded(client.get(path, follow_redirects=False))
    sign_in(client, archive_path, "Confidentiel")
    for path in PUBLIC_PAGES:
        page = client.get(path)
        assert_excluded(page)
        assert page.headers["cache-control"] == "no-store"
    assert not calls


def assert_excluded(page):
    assert page.headers["x-robots-tag"] == "noindex, nofollow"
    if "<title>" in page.text:
        doc = Document(page.text)
        assert not doc.canonicals and not doc.graphs
        assert not any(key.startswith(("og:", "twitter:")) for key in doc.meta)
        if "id=\"contenu\"" in page.text:
            assert doc.meta["robots"] == "noindex, nofollow"


def test_public_assets_revalidate(client_factory):
    client, calls = client_factory()
    url = "/static/brand/preview.jpg"
    asset = client.get(url)
    assert asset.status_code == 200 and "max-age=86400" in asset.headers["cache-control"]
    assert client.get(url, headers={"If-None-Match": asset.headers["etag"]}).status_code == 304
    assert not calls
