"""Marque publique, liens de confiance et continuité des sources navigateur."""

import pytest
from fastapi.testclient import TestClient

from app import brand, main
from test_admin_analytics import sign_in
from test_streaming import STUDIO, setup_studio, state


@pytest.mark.parametrize("host", ["", "bstracker.fr.invalid", "https://bstracker.fr", "unknown.invalid"])
def test_local_or_unknown_host_has_no_canonical(monkeypatch, client_factory, host):
    monkeypatch.setenv("BRAWL_HOSTNAME", host)
    monkeypatch.setenv("BRAWL_CONTACT_EMAIL", "private@example.org\r\nBcc: other@example.org")
    identity = brand.load_brand()
    assert identity.hostname is identity.contact is None
    assert identity.url == "https://brawliprout.fr"
    monkeypatch.setitem(main.templates.env.globals, "site_brand", identity)
    client, calls = client_factory()
    page = client.get("/", headers={"host": "bstracker.fr"})
    assert "BSTracker" in page.text and "Joue. Analyse. Progresse." in page.text
    assert 'rel="canonical"' not in page.text and 'property="og:image"' not in page.text
    assert "mailto:" not in page.text and not calls


@pytest.mark.parametrize("domain", [brand.LEGACY_DOMAIN, brand.DOMAIN])
def test_only_public_landings_can_advertise_configured_origin(monkeypatch, client_factory, archive_path, domain):
    monkeypatch.setenv("BRAWL_HOSTNAME", domain.upper())
    monkeypatch.setenv("BRAWL_CONTACT_EMAIL", "contact@example.org")
    monkeypatch.setitem(main.templates.env.globals, "site_brand", brand.load_brand())
    client, calls = client_factory()
    for path in ("/", "/clubs", "/recaps"):
        page = client.get(path, headers={"host": "elsewhere.invalid"})
        assert f'rel="canonical" href="https://{domain}{path}"' in page.text
        assert f'content="https://{domain}/static/brand/preview.jpg"' in page.text
        assert "mailto:contact@example.org" in page.text and "non affilié à Supercell" in page.text
        assert "x-robots-tag" not in page.headers
    for path in ("/?secret=test", "/connexion", "/inscription", "/streaming", "/overlay", "/overlay/state",
                 "/admin", "/recaps?semaine=2025-12-29", "/static/brand/preview.jpg?test=1", "/missing"):
        page = client.get(path, follow_redirects=False)
        assert page.headers["x-robots-tag"] == "noindex, nofollow"
        assert b'property="og:' not in page.content and b'rel="canonical"' not in page.content
    sign_in(client, archive_path, "Orion")
    home = client.get("/", follow_redirects=False)
    assert "noindex" in home.headers["x-robots-tag"] and 'rel="canonical"' not in home.text
    assert not calls


def test_same_overlay_before_and_after_domain_switch(client_factory, archive_path, monkeypatch):
    admin, calls, form = setup_studio(client_factory, archive_path)
    token = admin.post(STUDIO, data=form).json()["token"]
    previous = None
    for configured in (brand.LEGACY_DOMAIN, brand.DOMAIN):
        monkeypatch.setenv("BRAWL_HOSTNAME", configured)
        monkeypatch.setitem(main.templates.env.globals, "site_brand", brand.load_brand())
        for domain in (brand.LEGACY_DOMAIN, brand.DOMAIN):
            client = TestClient(main.app, base_url="https://" + domain, follow_redirects=False)
            source = client.get("/overlay#" + token)
            assert source.status_code == 200 and token not in source.text and "BSTracker" in source.text
            assert configured.upper() in source.text
            assert "noindex" in source.headers["x-robots-tag"] and "analytics" not in source.text
            assert client.get("/overlay/state").status_code == 404
            response = state(client, token)
            assert response.status_code == 200 and token not in response.text
            config = response.json()["config"]
            assert previous is None or config == previous
            previous = config
    assert not calls
