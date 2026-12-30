import asyncio
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import accounts, main
from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.collection import collect_periodically
from app.config import Settings
from app.email_verification import migrate_email_verification
from test_admin_analytics import PASSWORD, configure_umami, sign_in

SECTIONS = ('', '/utilisateurs', '/tracking', '/api', '/donnees', '/infrastructure', '/retention', '/umami')


def test_admin_sections_protect_get_and_post_and_exclude_analytics(client_factory, archive_path, monkeypatch):
    configure_umami(monkeypatch)
    client, requests = client_factory()
    normal = TestClient(main.app)
    sign_in(normal, archive_path, 'Joueur')
    for section in SECTIONS:
        path = '/admin' + section
        assert client.get(path, follow_redirects=False).status_code == 303
        assert normal.get(path).status_code == 403
    assert normal.post('/admin/utilisateurs', data={'query': 'private@example.net'}).status_code == 403
    sign_in(client, archive_path, 'Admin')
    set_admin(archive_path, 'Admin', enabled=True)
    for section in SECTIONS:
        page = client.get('/admin' + section)
        assert page.status_code == 200 and 'id="brawl-analytics"' not in page.text
        assert page.headers['cache-control'] == 'no-store'
        assert page.headers['referrer-policy'] == 'no-referrer'
        assert page.headers['x-robots-tag'] == 'noindex, nofollow'
    assert client.post('/admin/utilisateurs', data={'query': 'private@example.net'}).status_code == 403
    assert 'Données indisponibles' in client.get('/admin/infrastructure').text
    assert str(archive_path) not in client.get('/admin/infrastructure').text
    assert 'Statistiques intégrées indisponibles' in client.get('/admin/umami').text
    assert requests == []


def test_accounts_search_combines_filters_privately_and_orders_by_retained_activity(client_factory, archive_path):
    client, requests = client_factory()
    sign_in(client, archive_path, 'Admin')
    set_admin(archive_path, 'Admin', enabled=True)
    one = accounts.create_account(archive_path, 'Testeur1', PASSWORD)
    two = accounts.create_account(archive_path, 'Testeur2', PASSWORD)
    accounts.save_primary_profile(archive_path, one, '#TAG', 'Étoile')
    accounts.save_primary_profile(archive_path, two, '#TAG', 'Étoile')
    accounts.set_favorite(archive_path, one, '#FAV', name='Favori')
    migrate_email_verification(archive_path)
    now = int(datetime.now(timezone.utc).timestamp())
    with closing(sqlite3.connect(archive_path)) as db, db:
        ids = dict(db.execute('SELECT username,id FROM brawliprout_accounts'))
        db.execute('UPDATE brawliprout_accounts SET email=?, email_key=?, email_verified_at=? WHERE id=?',
                   ('test-secret@example.net', 'test-secret@example.net', now, ids['Testeur1']))
        db.execute('UPDATE brawliprout_sessions SET last_activity_at=? WHERE account_id=?', (now - 3600, ids['Testeur1']))
    page = client.get('/admin/utilisateurs')
    csrf = page.context['session_csrf_token']
    form = {'csrf_token': csrf, 'query': 'ÉTOILE', 'tracking': 'yes', 'verification': 'all', 'order': 'activity', 'page': '1'}
    result = client.post('/admin/utilisateurs', data=form)
    assert [row['username'] for row in result.context['accounts']] == ['Testeur2', 'Testeur1']
    for query in ('test-secret@example.net', '#tag', 'étoile'):
        selected = client.post('/admin/utilisateurs', data={**form, 'query': query, 'verification': 'yes'})
        assert not selected.url.query
        [row] = selected.context['accounts']
        assert row['username'] == 'Testeur1' and row['favorites'] == 1 and row['registered_at'] is not None
    for section in set(SECTIONS) - {'/utilisateurs'}:
        assert 'test-secret@example.net' not in client.get('/admin' + section).text
    assert client.get('/admin').context['growth']['verified'] == 1
    tracking = client.get('/admin/tracking')
    assert tracking.context['tags'] == {'#TAG': 2}
    assert "Pause API partagée" in tracking.text and "Archivage configuré" in tracking.text
    assert tracking.context['scheduled'] == 2  # le tag historique de la fixture s’ajoute
    assert requests == []


def test_old_archive_migrates_without_inventing_dates_and_counts_per_player(client_factory, archive_path):
    client, requests = client_factory()
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.executescript('''CREATE TABLE battles (
            player_tag TEXT, battle_key TEXT, battle_time TEXT, payload TEXT,
            PRIMARY KEY(player_tag, battle_key)
        );
        INSERT INTO battles VALUES ('#OLD', 'legacy', NULL, '{}');
        ''')
    now = datetime.now(timezone.utc)
    played_at = (now - timedelta(minutes=5)).isoformat()
    trophy = {'battleTime': played_at, 'event': {'mode': 'brawlBall'},
              'battle': {'type': 'ranked', 'trophyChange': 8}}
    ranked = {'battleTime': played_at, 'battle': {'type': 'soloRanked', 'mode': 'gemGrab'}}
    save_battles(archive_path, '#A', [trophy, trophy])
    save_battles(archive_path, '#B', [ranked])
    with closing(sqlite3.connect(archive_path)) as db, db:
        assert db.execute('SELECT archived_at FROM battles WHERE player_tag=?', ('#OLD',)).fetchone() == (None,)
    sign_in(client, archive_path, 'Admin')
    set_admin(archive_path, 'Admin', enabled=True)
    page = client.get('/admin/donnees?days=7')
    assert page.status_code == 200
    assert page.context['archives'] == {'total': 3, 'players': 3}
    assert sum(value for _, value in page.context['archived_daily']) == 2
    assert dict(page.context['categories']) == {'Trophées': 1, 'Classé': 1}
    assert dict(page.context['modes']) == {'brawlBall': 1, 'gemGrab': 1}
    assert requests == []


def test_legacy_accounts_have_no_invented_registration_date(client_factory, archive_path):
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.executescript(accounts.SCHEMA.replace('primary_name TEXT,\n        created_at INTEGER', 'primary_name TEXT'))
        db.execute("""INSERT INTO brawliprout_accounts (username,username_key,password_hash)
                      VALUES ('Legacy','legacy','fictif')""")
    client, _ = client_factory()
    sign_in(client, archive_path, 'Admin')
    set_admin(archive_path, 'Admin', enabled=True)
    page = client.get('/admin/utilisateurs')
    assert {row['username']: row['registered_at'] is None for row in page.context['accounts']} == {
        'Legacy': True, 'Admin': False,
    }


def test_coverage_warning_requires_previous_archive_and_a_full_unseen_journal(collector_factory, profile, battlelog):
    tag = profile['tag']
    first = battlelog['items'][:1]
    latest = [
        {'battleTime': (datetime(2026, 12, 15, tzinfo=timezone.utc) + timedelta(minutes=i)).isoformat()}
        for i in range(25)
    ]
    current = first

    def respond(request):
        if request.url.path.endswith('/battlelog'):
            return httpx.Response(200, json={'items': current})
        return httpx.Response(200, json=profile)

    async def scenario():
        nonlocal current
        collector, _ = collector_factory(respond)
        settings = Settings('fictif', tag)
        result = await collector.collect(settings, 'manuelle')
        assert result.inserted == 1 and not result.coverage_warning
        current = latest
        result = await collector.collect(settings, 'automatique')
        assert result.inserted == 25 and result.coverage_warning
        result = await collector.collect(settings, 'recherche')
        assert result.duplicates == 25 and not result.coverage_warning
        await collector.aclose()

    asyncio.run(scenario())


@pytest.mark.parametrize('limited', [True, False])
def test_scheduler_and_api_metrics_report_limits_and_network_without_exposing_errors(
    collector_factory, archive_path, monkeypatch, profile, battlelog, limited,
):
    monkeypatch.setenv('BRAWL_PLAYER_TAG', '#2ABC123')

    def respond(request):
        if request.url.path.endswith('/battlelog'):
            if limited:
                return httpx.Response(429, headers={'Retry-After': '4'})
            raise httpx.ConnectError('private-test-marker')
        return httpx.Response(200, json=profile)

    async def scenario():
        collector, requests = collector_factory(respond)
        assert collector.metrics.last is None
        task = asyncio.create_task(collect_periodically(collector, 1))
        try:
            async with asyncio.timeout(4):
                while collector.metrics.last is None:
                    await asyncio.sleep(.01)
            metrics = collector.metrics
            assert metrics.running and metrics.active is None
            assert metrics.interval == 1 and metrics.last.planned == metrics.last.processed == metrics.last.failed == 1
            assert metrics.last.successful == 0
            assert (metrics.next_at - metrics.last.ended_at).total_seconds() == (4 if limited else 1)
            rows = {row['endpoint']: row for row in metrics.api_summary(24)}
            assert rows['profil']['ok'] == 1
            assert rows['battlelog']['limited' if limited else 'network'] == 1
            assert 'private-test-marker' not in repr(rows) + metrics.last_error
            assert len(requests) == 2
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert not collector.metrics.running and collector.metrics.next_at is None
        fresh, _ = collector_factory()
        assert fresh.metrics.last is None and fresh.metrics.api_summary(720) == []

    asyncio.run(scenario())
