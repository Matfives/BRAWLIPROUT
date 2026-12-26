"""Lancer explicitement avec pytest et PYTHONPATH=tests;. depuis la racine."""

import json
from pathlib import Path

from conftest import (archive_path, battlelog, client_factory, collector_factory, isolated_config,
                      profile, registration_mailer)

from app import brand, main


def test_public_preview(client_factory, monkeypatch):
    client, calls = client_factory()
    monkeypatch.setenv("BRAWL_HOSTNAME", brand.DOMAIN)
    monkeypatch.delenv("BRAWL_CONTACT_EMAIL", raising=False)
    monkeypatch.setitem(main.templates.env.globals, "site_brand", brand.load_brand())
    pages = {}
    # Le catalogue était dans brand avant la phase 2.
    if hasattr(brand, "PUBLIC_PAGES"):
        paths = brand.PUBLIC_PAGES
    else:
        from app.seo import PUBLIC_PAGES
        paths = PUBLIC_PAGES
    for path in paths:
        page = client.get(path, follow_redirects=False)
        assert page.status_code == 200 and not page.cookies and not calls
        pages[path] = page.text
    Path(".pytest_cache/seo-public.json").write_text(json.dumps(pages), encoding="utf-8")
