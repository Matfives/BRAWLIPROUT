"""Pont local TestClient. Entrées JSON depuis live_ui.cjs, aucune écoute réseau."""
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "studio.db"
        os.environ.update(
            BRAWL_DB_PATH=str(path), BRAWL_API_TOKEN="test-only", BRAWL_PLAYER_TAG="",
            BRAWL_SECURE_COOKIES="false", BRAWL_UMAMI_WEBSITE_ID="", BRAWL_UMAMI_DOMAINS="",
        )
        from app import config
        config.ENV_FILE = Path(tmp) / ".env"
        from app import accounts
        from app.main import app
        from app.account_pages import SESSION_COOKIE
        from app.admin_access import set_admin
        from app.collection import Collector

        calls = []
        profile = json.loads(Path("tests/fixtures/profile.json").read_text(encoding="utf-8"))
        profile.update(name="Orion", tag="#2ABC123", trophies=52140)

        def mock(req):
            calls.append(req.url.path)
            return httpx.Response(200, json={"items": []} if req.url.path.endswith("battlelog") else profile)

        app.state.collector = Collector(path, lambda: httpx.AsyncClient(transport=httpx.MockTransport(mock)))
        token = accounts.create_account(path, "Orion", secrets.token_urlsafe(24))
        set_admin(path, "Orion", enabled=True)
        with TestClient(app) as admin:
            admin.cookies.set(SESSION_COOKIE, token)
            guest = TestClient(app)
            for line in sys.stdin:
                query = json.loads(line)
                client = admin if query["path"].startswith("/admin/") else guest
                response = client.request(
                    query["method"], query["path"], content=query.get("body"),
                    headers=query["headers"], follow_redirects=False,
                )
                print(json.dumps(dict(
                    id=query["id"], status=response.status_code, contentType=response.headers.get("content-type"),
                    body=response.text, calls=len(calls),
                )), flush=True)


if __name__ == "__main__":
    main()
