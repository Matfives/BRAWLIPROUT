import pytest

from app.admin_access import set_admin
from app.seo import PUBLIC_PAGES
from test_account_pages import _csrf
from test_admin_analytics import WEBSITE, sign_in
from test_registration_pages import EMAIL, PATH, _complete, _send


def legal_config(monkeypatch):
    for field in ("HOST", "TRANSFERS", "LIMITS"):
        monkeypatch.setenv("BRAWL_LEGAL_" + field, f"{field} <fictif>")
    monkeypatch.setenv("BRAWL_LEGAL_APPROVED", "1")


@pytest.mark.parametrize("flag", [None, "0", "true"])
def test_no_measurement_even_with_old_settings(client_factory, archive_path, monkeypatch, flag):
    if flag is not None:
        monkeypatch.setenv("BRAWL_UMAMI_ENABLED", flag)
    monkeypatch.setenv("BRAWL_UMAMI_WEBSITE_ID", WEBSITE)
    monkeypatch.setenv("BRAWL_UMAMI_DOMAINS", "testserver")
    client, calls = client_factory()
    for path in (*PUBLIC_PAGES, "/inscription", "/overlay", "/connexion"):
        response = client.get(path)
        assert response.status_code == 200
        assert all(t not in response.text for t in (WEBSITE, "cloud.umami", "analytics.js", "brawl-analytics"))
    assert client.get("/static/analytics.js").status_code == 404
    sign_in(client, archive_path, "Admin")
    set_admin(archive_path, "Admin", enabled=True)
    admin = client.get("/admin/umami")
    assert "désactivée" in admin.text and "cloud.umami" not in admin.text
    assert "Comptes vérifiés" in client.get("/admin").text and not calls


def test_footer_and_approved_information_only(client_factory, monkeypatch):
    client, calls = client_factory()
    for path in ("/mentions-legales", "/confidentialite"):
        assert client.get(path).status_code == 404 and path not in client.get("/").text
    legal_config(monkeypatch)
    for field in ("HOST", "TRANSFERS", "LIMITS", "APPROVED"):
        with monkeypatch.context() as patch:
            patch.delenv("BRAWL_LEGAL_" + field)
            assert client.get("/confidentialite").status_code == 404
    for path in ("/mentions-legales", "/confidentialite"):
        assert f'href="{path}"' in client.get("/").text and path not in PUBLIC_PAGES
        page = client.get(path)
        assert page.status_code == client.head(path).status_code == 200
        assert page.headers["x-robots-tag"] == "noindex, nofollow"
        assert "no-store" in page.headers["cache-control"]
        assert "contact@bstracker.fr" in page.text and "&lt;fictif&gt;" in page.text
        assert "analytics.js" not in page.text and "Mathis Poisson" in page.text
        assert path not in client.get("/overlay").text
    assert "objectifs de conservation" in client.get("/confidentialite").text
    assert 'href="/confidentialite"' in client.get(PATH).text
    monkeypatch.setenv("BRAWL_UMAMI_ENABLED", "1")
    assert client.get("/confidentialite").status_code == 404 and not calls


def test_age_declaration_before_mail_and_before_creation(client_factory, registration_mailer):
    client, calls = client_factory()
    start = client.get(PATH)
    assert 'name="age_15" value="yes" required' in start.text and 'type="date"' not in start.text
    assert 'name="age_15"' not in client.get("/mot-de-passe-oublie").text
    for fields in ({}, {"age_15": "no"}, {"age_15": ["yes", "yes"]}):
        reply = client.post(PATH, data=dict(action="send", csrf_token=_csrf(start), email=EMAIL, **fields))
        assert reply.status_code == 422 and "15 ans" in reply.text
    assert not registration_mailer.messages
    assert _send(client).status_code == 303
    code = registration_mailer.messages[-1][1]
    form = client.get(PATH)
    assert _complete(client, form, code, age_15="").status_code == 422
    assert _complete(client, form, code).status_code == 303
    assert "représentant" in client.get("/parametres").text and not calls


def test_external_withdrawal_survives_restore_and_prevents_recollection(
        client_factory, archive_path, tmp_path, battlelog, monkeypatch):
    import asyncio

    from app import main
    from app.battle_archive import save_battles
    from app.collection import _collect_cycle
    from app.config import Settings
    from app.sqlite_backup import backup_database, prepare_restored_database
    from test_domain_migration import configure, OLD
    from test_streaming import TAG, setup_studio, state

    client, calls, fields = setup_studio(client_factory, archive_path)
    token = client.post("/admin/streaming", data=fields).json()["token"]
    assert state(client, token).status_code == 200
    save_battles(archive_path, TAG, battlelog["items"])
    restored = tmp_path / "restored.sqlite3"
    backup_database(archive_path, restored)
    prepare_restored_database(restored, quarantine=True)
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", TAG[1:].lower())
    assert state(client, token).status_code == 404
    configure(monkeypatch)
    collector = main.app.state.collector
    assert collector.latest(TAG) is None
    for db in (archive_path, restored):
        collector.archive_path = db
        for path in ("/joueurs/2ABC123", "/joueurs/2abc123/trophees", "/joueurs?tag=%232abc123",
                     "/joueurs/2ABC123/ranked", "/recaps?tag=2ABC123", "/joueurs/2ABC123/brawlers"):
            response = client.get(OLD + path, follow_redirects=False)
            assert response.status_code == 404 and "location" not in response.headers
        asyncio.run(_collect_cycle(collector, 900))
        assert collector.reserve(Settings("test", TAG), "manuelle", update_legacy=False) is None
    assert not calls
