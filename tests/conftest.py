import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, main

FIXTURES = Path(__file__).parent / "fixtures"
TEST_TOKEN = "jeton-fictif-secret-pour-les-tests"


@pytest.fixture
def archive_path(tmp_path):
    return tmp_path / "battles.sqlite3"


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch, tmp_path, archive_path):
    # La page utilise une configuration et une base temporaires pendant les tests.
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(main, "ARCHIVE_DB", archive_path)
    monkeypatch.setenv("BRAWL_API_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "2abc123")
    yield
    main.app.dependency_overrides.clear()


@pytest.fixture
def profile():
    return json.loads((FIXTURES / "profile.json").read_text(encoding="utf-8"))


@pytest.fixture
def battlelog():
    return json.loads((FIXTURES / "battlelog.json").read_text(encoding="utf-8"))


@pytest.fixture
def client_factory(profile, battlelog):
    def make_client(handler=None):
        requests = []

        def respond(request):
            requests.append(request)
            if handler:
                return handler(request)
            return httpx.Response(200, json=battlelog if request.url.path.endswith("/battlelog") else profile)

        async def mock_client():
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                yield client

        main.app.dependency_overrides[main.get_http_client] = mock_client
        return TestClient(main.app), requests

    return make_client
