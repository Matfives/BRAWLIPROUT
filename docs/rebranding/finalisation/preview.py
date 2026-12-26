"""Fixture à rejouer explicitement avec pytest depuis la racine."""

import json
from pathlib import Path

from conftest import (archive_path, battlelog, client_factory, collector_factory, isolated_config,
                      profile, registration_mailer)
from app.seo import PUBLIC_PAGES
from test_admin_analytics import WEBSITE
from test_privacy import legal_config


def test_preview(client_factory, monkeypatch):
    client, calls = client_factory()
    legal_config(monkeypatch)
    monkeypatch.setenv("BRAWL_UMAMI_WEBSITE_ID", WEBSITE)
    monkeypatch.setenv("BRAWL_UMAMI_DOMAINS", "localhost,testserver")
    pages = {}
    for path in (*PUBLIC_PAGES, "/mentions-legales", "/confidentialite", "/inscription", "/overlay"):
        response = client.get(path)
        assert response.status_code == 200 and not calls
        pages[path] = response.text
    Path(".pytest_cache/legal-preview.json").write_text(json.dumps(pages), encoding="utf-8")
