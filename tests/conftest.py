import json
import secrets
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app import account_pages, config
from app.collection import Collector

# Avant les fixtures, l'import de l'application ne doit pas ouvrir le .env réel.
with patch.dict("os.environ", BRAWL_DB_PATH=".pytest_cache/initial.sqlite3"):
    from app import main

FIXTURES = Path(__file__).parent / "fixtures"
TEST_TOKEN = "jeton-fictif-secret-pour-les-tests"


@pytest.fixture
def archive_path(tmp_path):
    return tmp_path / "battles.sqlite3"


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch, tmp_path):
    # La page utilise une configuration temporaire pendant les tests.
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("BRAWL_API_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "2abc123")
    monkeypatch.delenv("BRAWL_DB_PATH", raising=False)
    monkeypatch.delenv("BRAWL_COLLECT_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("BRAWL_MAP_CENTER_AUTO_ENABLED", raising=False)
    monkeypatch.delenv("BRAWL_MAP_CENTER_HISTORY_ENABLED", raising=False)
    monkeypatch.delenv("BRAWL_RANKED_V3_ENABLED", raising=False)
    monkeypatch.delenv("BRAWL_COMMUNITY_META_ENABLED", raising=False)
    monkeypatch.delenv("BRAWL_LOCAL_DASHBOARD_ENABLED", raising=False)
    monkeypatch.delenv("BRAWL_SECURE_COOKIES", raising=False)
    monkeypatch.delenv("BRAWL_EMAIL_CODE_SECRET", raising=False)
    monkeypatch.delenv("BRAWL_EMAIL_PROVIDER", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("BRAWL_EMAIL_FROM", raising=False)
    monkeypatch.delenv("BRAWL_WITHDRAWN_TAGS", raising=False)
    for field in ("APPROVED", "HOST", "TRANSFERS", "LIMITS"):
        monkeypatch.delenv("BRAWL_LEGAL_" + field, raising=False)
    monkeypatch.delenv("BRAWL_UMAMI_ENABLED", raising=False)
    monkeypatch.delenv("BRAWL_UMAMI_WEBSITE_ID", raising=False)
    monkeypatch.delenv("BRAWL_UMAMI_DOMAINS", raising=False)


@pytest.fixture
def profile():
    return json.loads((FIXTURES / "profile.json").read_text(encoding="utf-8"))


@pytest.fixture
def battlelog():
    return json.loads((FIXTURES / "battlelog.json").read_text(encoding="utf-8"))


@pytest.fixture
def collector_factory(archive_path, profile, battlelog):
    original_collector = main.app.state.collector

    def make_client(handler=None):
        requests = []

        def respond(request):
            requests.append(request)
            if handler:
                return handler(request)
            return httpx.Response(200, json=battlelog if request.url.path.endswith("/battlelog") else profile)

        def mock_client():
            return httpx.AsyncClient(transport=httpx.MockTransport(respond))

        main.app.state.collector = Collector(archive_path, mock_client)
        return main.app.state.collector, requests

    yield make_client
    main.app.state.collector = original_collector


@pytest.fixture
def registration_mailer(monkeypatch, isolated_config):
    class Mailer:
        def __init__(self):
            self.messages = []
            self.failure = None
            self.reset_messages = []
            self.notifications = []
            self.reset_failure = None
            self.notification_failure = None
            self.settings_codes = []
            self.email_notifications = []
            self.settings_failure = None
            self.password_notifications = []
            self.deletion_codes = []
            self.deletion_notifications = []
            self.deletion_failure = None

        def send_code(self, email, code):
            self.messages.append((email, code))
            if self.failure is not None:
                raise self.failure

        def send_password_reset_code(self, email, code):
            self.reset_messages.append((email, code))
            if self.reset_failure is not None:
                raise self.reset_failure

        def send_password_changed(self, email, *, keep_current_session=False):
            notifications = self.password_notifications if keep_current_session else self.notifications
            notifications.append(email)
            if self.notification_failure is not None:
                raise self.notification_failure

        def send_account_email_code(self, email, code, *, previous):
            self.settings_codes.append((email, code, previous))
            if self.settings_failure is not None:
                raise self.settings_failure

        def send_email_changed(self, email):
            self.email_notifications.append(email)
            if self.notification_failure is not None:
                raise self.notification_failure

        def send_account_deletion_code(self, email, code):
            self.deletion_codes.append((email, code))
            if self.deletion_failure is not None:
                raise self.deletion_failure

        def send_account_deleted(self, email):
            self.deletion_notifications.append(email)
            if self.notification_failure is not None:
                raise self.notification_failure

    mailer = Mailer()
    monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", secrets.token_hex(32))
    monkeypatch.setattr(account_pages, "ResendEmailSender", lambda: mailer)
    return mailer


@pytest.fixture
def client_factory(collector_factory, registration_mailer):
    def make_client(handler=None):
        _, requests = collector_factory(handler)
        return TestClient(main.app, client=("192.0.2.1", 50000)), requests

    return make_client
