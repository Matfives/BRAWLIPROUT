import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import accounts, main
from app.account_pages import SESSION_COOKIE
from app.admin_access import is_admin, set_admin
from app.admin_stats import read_accounts, read_overview
from app.battle_archive import save_battles
from app.collection import CollectionResult

PASSWORD = 'un-mot-de-passe-pour-tests'
WEBSITE = '4341fb32-ff83-4afa-9955-2901b45ffe2e'


def sign_in(client, path, username):
    token = accounts.create_account(path, username, PASSWORD)
    client.cookies.set(SESSION_COOKIE, token)
    return token


def test_admin_access_is_explicit_and_revocation_applies_immediately(client_factory, archive_path):
    guest, requests = client_factory()
    response = guest.get('/admin', follow_redirects=False)
    assert response.status_code == 303 and response.headers['location'] == '/connexion'
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['x-robots-tag'] == 'noindex, nofollow'
    sign_in(guest, archive_path, 'Matfives')
    assert guest.get('/admin').status_code == 403  # Le pseudo seul ne confère aucun droit.
    assert 'href="/admin"' not in guest.get('/').text
    account_id = set_admin(archive_path, 'mAtFiVeS', enabled=True)
    assert is_admin(archive_path, account_id)
    admin = guest.get('/admin')
    assert admin.status_code == 200 and 'Administration' in admin.text
    assert 'href="/admin"' in guest.get('/').text
    other = TestClient(main.app)
    sign_in(other, archive_path, 'Camille')
    assert other.get('/admin?username=Matfives').status_code == 403
    assert other.post('/admin', data={'is_admin': 1}).status_code == 405
    set_admin(archive_path, 'Matfives', enabled=False)
    assert guest.get('/admin').status_code == 403
    assert requests == []


def test_grant_requires_existing_account_and_role_survives_new_session(client_factory, archive_path):
    first, _ = client_factory()
    token = sign_in(first, archive_path, 'Matfives')
    with pytest.raises(ValueError):
        set_admin(archive_path, 'Absent', enabled=True)
    set_admin(archive_path, 'Matfives', enabled=True)
    fresh, _ = client_factory()
    fresh.cookies.set(SESSION_COOKIE, token)
    assert fresh.get('/admin').status_code == 200
    accounts.end_session(archive_path, token)
    assert fresh.get('/admin', follow_redirects=False).status_code == 303


def test_admin_overview_counts_and_paginates_without_exposing_credentials(client_factory, archive_path):
    client, requests = client_factory()
    token = sign_in(client, archive_path, 'Matfives')
    set_admin(archive_path, 'Matfives', enabled=True)
    accounts.save_primary_profile(archive_path, token, '#ABC', 'Un joueur')
    accounts.set_favorite(archive_path, token, '#DEF', name='Favori')
    save_battles(archive_path, '#ABC', [{'battleTime': '20261210T000000.000Z'}])
    # Même partie archivée pour un autre joueur : deux enregistrements assumés.
    save_battles(archive_path, '#DEF', [{'battleTime': '20261210T000000.000Z'}])
    main.app.state.collector._latest['#ABC'] = CollectionResult(
        fetched_at=datetime.now(timezone.utc), battles_error='secret à ne pas afficher',
    )
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.executemany(
            'INSERT INTO brawliprout_accounts (username, username_key, password_hash) VALUES (?, ?, ?)',
            [(f'Joueur{i}', f'joueur{i}', 'hash-non-public') for i in range(55)],
        )
    now = datetime.now(timezone.utc)
    overview = read_overview(archive_path, now)
    assert (overview['growth']['total'], overview['tags'], overview['favorite_count'], overview['archives']) == (
        56, {'#ABC': 1}, 1, {'total': 2, 'players': 2},
    )
    assert len(read_accounts(archive_path, '', 'all', 'all', 'registered', 1, now)['accounts']) == 50
    assert len(read_accounts(archive_path, '', 'all', 'all', 'registered', 2, now)['accounts']) == 6
    page = client.get('/admin')
    tracking = client.get('/admin/tracking')
    assert tracking.context['failed'] == 1
    assert 'secret à ne pas afficher' not in page.text
    assert 'hash-non-public' not in page.text and token not in page.text and PASSWORD not in page.text
    assert client.get('/admin/utilisateurs?page=999').context['page'] == 2
    assert client.get('/admin/utilisateurs?page=0').status_code == 422
    assert client.get('/admin/utilisateurs?page=2').headers['cache-control'] == 'no-store'
    assert requests == []


def test_missing_or_unreadable_admin_tables_fail_closed(client_factory, archive_path):
    client, _ = client_factory()
    token = sign_in(client, archive_path, 'Matfives')
    account = accounts.read_account(archive_path, token)
    assert not is_admin(archive_path, account.id)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute('CREATE TABLE brawliprout_admins (wrong_column INTEGER)')
    assert client.get('/admin').status_code == 403


def configure_umami(monkeypatch):
    monkeypatch.setenv("BRAWL_UMAMI_ENABLED", "1")
    monkeypatch.setenv('BRAWL_UMAMI_WEBSITE_ID', WEBSITE)
    monkeypatch.setenv('BRAWL_UMAMI_DOMAINS', 'testserver')


def test_umami_disabled_by_default_and_restricted_to_explicit_hosts(client_factory, monkeypatch):
    client, _ = client_factory()
    assert 'id="brawl-analytics"' not in client.get('/').text
    configure_umami(monkeypatch)
    home = client.get('/')
    assert f'data-website="{WEBSITE}"' in home.text
    assert 'data-path="/"' in home.text
    assert 'id="brawl-analytics"' not in TestClient(main.app, base_url='http://localhost').get('/').text
    monkeypatch.setenv('BRAWL_UMAMI_WEBSITE_ID', 'invalid\" onload=alert(1)')
    assert 'id="brawl-analytics"' not in client.get('/').text


def test_umami_excludes_private_routes_and_normalizes_player_paths(client_factory, archive_path, monkeypatch):
    configure_umami(monkeypatch)
    client, _ = client_factory()
    assert 'id="brawl-analytics"' not in client.get('/connexion').text
    assert 'id="brawl-analytics"' not in client.get('/inscription').text
    public = client.get('/joueurs/2ABC123?q=private-search')
    assert public.context['umami']['path'] == '/joueurs/detail'
    assert public.context['umami']['website'] == WEBSITE
    sign_in(client, archive_path, 'Matfives')
    set_admin(archive_path, 'Matfives', enabled=True)
    assert 'id="brawl-analytics"' not in client.get('/admin').text
    assert 'id="brawl-analytics"' not in client.get('/local/tableau-de-bord').text


def test_umami_only_loads_on_anonymous_pages_without_account_data(client_factory, archive_path, monkeypatch):
    configure_umami(monkeypatch)
    client, _ = client_factory()
    assert 'id="brawl-analytics"' in client.get('/').text
    token = sign_in(client, archive_path, 'CompteTest')
    assert accounts.save_primary_profile(archive_path, token, '#2ABC123', 'Jade de test')
    set_admin(archive_path, 'CompteTest', enabled=True)
    for path in ('/', '/tableau-de-bord', '/objectifs', '/skins', '/joueurs/2ABC123', '/parametres', '/admin'):
        response = client.get(path)
        assert response.status_code == 200 and 'Menu du compte CompteTest' in response.text
        assert 'id="brawl-analytics"' not in response.text
        assert response.headers['cache-control'] == 'no-store'
        assert response.headers['referrer-policy'] == 'no-referrer'


def test_invalid_private_query_returns_a_generic_uncacheable_error(client_factory, archive_path, monkeypatch):
    configure_umami(monkeypatch)
    client, requests = client_factory()
    sign_in(client, archive_path, 'CompteTest')
    set_admin(archive_path, 'CompteTest', enabled=True)
    response = client.get('/admin/utilisateurs', params={'page': 'marqueur-confidentiel@example.net'})
    assert response.status_code == 422 and response.json() == {'detail': 'Requête invalide.'}
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['referrer-policy'] == 'no-referrer'
    assert not requests


def test_invalid_public_search_does_not_render_accidentally_pasted_private_data(client_factory, monkeypatch):
    configure_umami(monkeypatch)
    visitor, requests = client_factory()
    marker = 'marqueur-confidentiel@example.net'
    response = visitor.get('/joueurs', params={'tag': marker})
    assert response.status_code == 400 and 'Tag du joueur invalide' in response.text
    assert marker not in response.text and not requests
