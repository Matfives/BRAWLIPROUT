"""Les deux origines utilisent la même application, jamais un deuxième collecteur."""

import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import accounts, brand, main
from app.admin_access import set_admin
from app.collection import CollectionResult
from app.domain_migration import SOURCES, public_redirect
from app.email_verification import RESEND_SECONDS
from app.seo import PUBLIC_PAGES
from starlette.requests import Request
from test_account_deletion import FORM, _confirm, _delete_post, _start
from test_account_pages import PASSWORD, _csrf
from test_account_settings import settings_client
from test_password_reset import NEW_PASSWORD, _complete as finish_reset, _request_code
from test_registration_pages import EMAIL, _complete, _send
from test_streaming import CONFIG, TAG, state

NEW = "https://" + brand.DOMAIN
OLD = "https://" + brand.LEGACY_DOMAIN


def configure(monkeypatch, hostname=brand.DOMAIN, redirects="1"):
    monkeypatch.setenv("BRAWL_PUBLIC_REDIRECTS", redirects)
    monkeypatch.setenv("BRAWL_HOSTNAME", hostname)
    monkeypatch.setitem(main.templates.env.globals, "site_brand", brand.load_brand())


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_one_hop_public_links(client_factory, monkeypatch, method):
    client, calls = client_factory()
    configure(monkeypatch)
    paths = {path: path for path in PUBLIC_PAGES}
    paths.update({
        "/joueurs/2abc123": "/joueurs/2ABC123",
        "/joueurs?tag=%232abc123": "/joueurs/2ABC123",
        "/clubs?tag=BPP&days=30": "/clubs/BPP?days=30",
        "/clubs/bpp?days=7": "/clubs/BPP?days=7",
        "/joueurs/TAG/trophees?series=prestige&period=30": "/joueurs/TAG/trophees?series=prestige&period=30",
        "/joueurs/TAG/ranked?mode=bounty&page=2": "/joueurs/TAG/ranked?mode=bounty&page=2",
        "/joueurs/TAG/modes/showdown?format=solo": "/joueurs/TAG/modes/showdown?format=solo",
        "/joueurs/TAG/brawlers?sort=prestige": "/joueurs/TAG/brawlers?sort=prestige",
        "/recaps?tag=%23bpp&type_bilan=club&semaine=2025-12-29": "/recaps?tag=BPP&type_bilan=club&semaine=2025-12-29",
    })
    for host in SOURCES:
        for path, target in paths.items():
            reply = client.request(method, "https://" + host + path, follow_redirects=False)
            assert reply.status_code == 301 and reply.headers["location"] == NEW + target
            assert reply.headers["referrer-policy"] == "no-referrer" and "no-store" in reply.headers["cache-control"]
            if target in PUBLIC_PAGES:
                assert client.request(method, NEW + target, follow_redirects=False).status_code == 200
    assert not calls


def test_only_safe_fields_can_cross_domains(client_factory, monkeypatch):
    client, calls = client_factory()
    configure(monkeypatch)
    for path in ["/?token=private", "/recaps?tag=X&tag=TAG", "/recaps?tag=TAG%26code%3Dprivate",
                 "/recaps?type_bilan=private", "/recaps?semaine=bad", "/recaps?semaine=2099-01-05", "/recaps?tag=TAG&email=a%40b.fr",
                 "/guides/classe?retour=private", "/connexion", "/overlay", "/overlay/state", "/parametres",
                 "/admin", "/streaming", "/static/overlay.css", "/inscription", "/robots.txt", "/sitemap.xml"]:
        result = client.get(OLD + path, follow_redirects=False)
        assert not result.headers.get("location", "").startswith("http")
    for headers in [{"authorization": "Bearer private"}, {"cookie": "__Host-brawliprout_session=private"},
                    {"cookie": "brawliprout_registration=private"}, {"host": "brawliprout.fr.invalid"}]:
        assert client.get(OLD + "/", headers=headers, follow_redirects=False).status_code == 200
    assert client.head(NEW + "/clubs?code=TAG").status_code == 405
    assert client.post(OLD + "/", follow_redirects=False).status_code == 405
    assert client.post(OLD + "/streaming", follow_redirects=False).status_code == 403
    assert client.post(OLD + "/overlay/state", follow_redirects=False).status_code == 405
    for path, query in [("/joueurs/TAG/ranked", b"map=private"), ("/joueurs/TAG", b"code=private"),
                        ("/clubs/TAG", b"days=7&days=30"), ("/clubs/TAG", b"days=secret"),
                        ("/joueurs/TAG/trophees", b"period=1%0D%0A"), ("/joueurs/TAG", b"tag=%ff"),
                        ("/joueurs/TAG/brawlers", b"q=private"), ("/joueurs/TAG/favori", b"")]:
        req = Request(dict(type="http", path=path, method="GET", scheme="https", query_string=query,
                           headers=[(b"host", b"brawliprout.fr")]))
        assert public_redirect(req, brand.load_brand()) is None
    assert not calls


def test_coexistence_switch_and_rollback(client_factory, monkeypatch):
    client, calls = client_factory()
    collector = main.app.state.collector
    monkeypatch.setenv("BRAWL_SITEMAP_ENABLED", "0")
    for hostname, flag in [(brand.LEGACY_DOMAIN, "0"), (brand.DOMAIN, "0"), (brand.DOMAIN, "1"),
                           (brand.LEGACY_DOMAIN, "1"), (brand.LEGACY_DOMAIN, "0")]:
        configure(monkeypatch, hostname, flag)
        for host in SOURCES | {brand.DOMAIN}:
            url = "https://" + host
            reply = client.get(url + "/", follow_redirects=False)
            if hostname == brand.DOMAIN and flag == "1" and host != hostname:
                assert reply.status_code == 301 and reply.headers["location"] == NEW + "/"
            else:
                assert reply.status_code == 200
                assert f'rel="canonical" href="https://{hostname}/"' in reply.text
                assert f'content="https://{hostname}/static/brand/preview.jpg"' in reply.text
            assert client.get(url + "/sitemap.xml").status_code == 404
        assert main.app.state.collector is collector
    assert not calls


def test_finish_signup_then_reset_and_delete_across_cutover(settings_client, monkeypatch, registration_mailer):
    client, clock, calls = settings_client
    client.base_url = OLD
    configure(monkeypatch, brand.LEGACY_DOMAIN, "0")
    assert _send(client).status_code == 303
    configure(monkeypatch)
    completed = _complete(client, client.get("/inscription"), registration_mailer.messages[-1][1])
    assert completed.status_code == 303 and completed.headers["location"] == "/tableau-de-bord"
    cookie = next(c for c in completed.headers.get_list("set-cookie") if "session=" in c)
    assert cookie.startswith("__Host-") and "Domain=" not in cookie
    assert all(value in cookie for value in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"))
    assert client.get(OLD + "/", follow_redirects=False).status_code == 200
    assert client.get(NEW + "/parametres", follow_redirects=False).status_code == 303
    clock.now += RESEND_SECONDS
    assert _request_code(client, EMAIL).status_code == 303
    reset = finish_reset(client, client.get("/mot-de-passe-oublie"), registration_mailer.reset_messages[-1][1])
    assert reset.status_code == 303 and reset.headers["location"].startswith("/connexion")
    client.base_url = NEW
    form = client.get("/connexion")
    data = {"username": "Jade", "password": NEW_PASSWORD}
    assert client.post("/connexion", data=data).status_code == 403
    assert client.post("/connexion", data=dict(data, csrf_token=_csrf(form)), follow_redirects=False).status_code == 303
    assert client.get("/parametres").status_code == 200
    assert client.get(OLD + "/parametres", follow_redirects=False).status_code == 303
    assert _start(client).status_code != 303  # L’ancien mot de passe n’autorise plus la suppression.
    clock.now += RESEND_SECONDS
    result = _delete_post(client, client.get(FORM), "start_deletion", current_password=NEW_PASSWORD)
    assert result.status_code == 303
    done = _confirm(client, client.get(FORM), registration_mailer.deletion_codes[-1][1])
    assert done.status_code == 303 and done.headers["location"] == "/?compte=supprime"
    assert not calls


def test_two_streamers_keep_their_own_sources(client_factory, archive_path, monkeypatch):
    _, calls = client_factory()
    guest = TestClient(main.app, follow_redirects=False)
    sources = []
    for origin, name, tag in [(OLD, "Orion", TAG), (NEW, "Nova", "#2ABC456")]:
        configure(monkeypatch, origin.split("//")[1])
        admin = TestClient(main.app, base_url=origin, follow_redirects=False)
        session = accounts.create_account(archive_path, name, PASSWORD)
        admin.cookies.set("__Host-brawliprout_session", session, domain=origin.split("//")[1], path="/")
        set_admin(archive_path, name, enabled=True)
        assert accounts.save_primary_profile(archive_path, session, tag, name)
        admin.app.state.collector._latest[tag] = CollectionResult(
            profile=dict(tag=tag, name=name, trophies=17), fetched_at=datetime.now(timezone.utc))
        studio = admin.get("/streaming")
        form = dict(action="issue", tag=tag, config=json.dumps(CONFIG), csrf_token=studio.context["csrf_token"])
        token = admin.post("/streaming", data=form).json()["token"]
        sources.append((admin, form, token, name))
    for admin, form, token, name in sources:
        for domain in (OLD, NEW):
            shell = guest.get(domain + "/overlay#" + token)
            assert shell.status_code == 200 and token not in shell.text and "analytics" not in shell.text
            assert "connect-src 'self'" in shell.headers["content-security-policy"]
            guest.base_url = domain
            assert guest.get("/overlay/state").status_code == 404
            response = state(guest, token)
            assert response.status_code == 200 and token not in response.text
            assert response.json()["profile"]["name"] == name
            assert response.headers["referrer-policy"] == "no-referrer"
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["x-robots-tag"] == "noindex, nofollow"
        assert admin.post("/streaming", data=dict(form, action="revoke", csrf_token="")).status_code == 403
        assert admin.post("/streaming", data=dict(form, action="revoke")).status_code == 200
        assert state(guest, token).status_code == 404
    assert not calls
