import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import accounts, esport, main
from app.account_pages import AccountSession
from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.collection import CollectionResult
from app.sqlite_backup import (InvalidBackup, backup_database, prepare_restored_database,
                               verify_database, verify_esport)
from test_admin_analytics import configure_umami, sign_in


def login(path, username):
    client = TestClient(main.app)
    token = sign_in(client, path, username)
    client.session = AccountSession(accounts.read_account(path, token), token)
    return client


def post(client, url, action, status=303, **fields):
    result = client.post(url, data=dict(csrf_token=client.session.csrf_token, action=action,
                                        **{"confirm": "yes", **fields}), follow_redirects=False)
    assert result.status_code == status, result.text[-1100:]
    if status == 303:
        return result.headers["location"]


@pytest.fixture
def space(client_factory, archive_path):
    guest, calls = client_factory()
    owner = login(archive_path, "Owner")
    url = post(owner, "/esport", "create", name="Éclipse", region="FR")
    team = post(owner, url, "create_roster", name="Pro", category="Ligue")
    return guest, owner, url, team, calls


def test_directory_and_isolation(space, archive_path, monkeypatch):
    guest, owner, url, team, calls = space
    other = login(archive_path, "Other")
    configure_umami(monkeypatch)
    assert guest.get("/esport/creer", follow_redirects=False).status_code == 303
    assert guest.post("/esport", data={"action": "create"}, follow_redirects=False).status_code == 303
    assert "Éclipse" in owner.get("/esport/mes-organisations").text
    assert "Éclipse" not in other.get("/esport/mes-organisations").text
    for client in (guest, other):
        assert "Éclipse" not in client.get("/esport").text
        for target in (url, team):
            assert client.get(target).status_code == 404
    assert owner.post(url, data={"action": "archive", "confirm": "yes"}).status_code == 403
    post(other, url, "edit", 404, name="Non")
    post(owner, url, "archive", 422, confirm="")
    for link in ("http://example.org", "javascript:alert(1)", "https://a.fr@b.fr", "https://a.fr\\x"):
        post(owner, url, "edit", 422, name="Non", links=link)
    assert post(owner, url, "edit", name="Éclipse", description="<script>x()</script>",
                links="https://example.org/club", visibility="public") == url
    public = guest.get(url)
    assert "Éclipse" in guest.get("/esport").text
    assert "&lt;script&gt;" in public.text and "<script>x()" not in public.text
    assert 'href="https://example.org/club"' in public.text
    assert 'id="brawl-analytics"' not in public.text and public.headers["cache-control"] == "no-store"
    assert team not in public.text and guest.get(team).status_code == 404
    post(other, url, "add", 403, roster=1, tag="ABC", role="captain")
    post(owner, url, "edit_roster", name="Elite", roster=1, visibility="public")
    assert team in guest.get(url).text and "Elite" in guest.get(team).text
    second = post(other, "/esport", "create", name="Second")
    post(other, second, "archive_roster", 404, roster=1)
    assert guest.get(second + "/rosters/1").status_code == 404
    post(owner, url, "archive")
    assert guest.get(team).status_code == guest.get(url).status_code == 404
    assert "Elite" in owner.get(team).text
    post(owner, url, "create_roster", 409, name="Non")
    assert not calls


def test_account_bound_invites_and_revocation(space, archive_path):
    _, owner, url, _, _ = space
    coach = login(archive_path, "Coach")
    third = login(archive_path, "Third")
    post(owner, url, "add", roster=1, tag="COACH", role="coach")
    accounts.save_primary_profile(archive_path, coach.session.token, "#COACH", "Coach")
    post(coach, url, "create_roster", 404, name="Non")
    post(owner, url, "invite", username="coach")
    assert "Éclipse" in coach.get("/esport/mes-organisations").text
    assert coach.get(url).status_code == 404
    post(third, "/esport", "accept", 409, invite=1)
    post(owner, url, "revoke", invite=1)
    post(coach, "/esport", "accept", 409, invite=1)
    post(owner, url, "invite", username="Coach")
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("UPDATE esport_invites SET expires_at=1 WHERE id=2")
    post(coach, "/esport", "accept", 409, invite=2)
    post(owner, url, "invite", username="Coach")
    post(coach, "/esport", "accept", invite=3)
    post(coach, "/esport", "accept", 409, invite=3)
    post(coach, url, "create_roster", name="Academy")
    assert "Academy" in owner.get(url).text
    for action in ("archive", "edit", "invite", "demote", "revoke"):
        post(coach, url, action, 403, username="Third")
    assert coach.get("/admin/esport").status_code == 403
    post(owner, url, "demote", account=coach.session.account.id)
    assert coach.get(url).status_code == 404
    post(coach, "/esport", "accept", 409, invite=3)


def test_composition_privacy_profiles_history_and_quota(space, archive_path, monkeypatch):
    guest, owner, url, team, calls = space
    post(owner, url, "edit", name="Public", visibility="public")
    post(owner, url, "edit_roster", roster=1, name="Pro", visibility="public")
    post(owner, url, "add", roster=1, tag=" abc ", role="starter")
    post(owner, url, "add", 409, roster=1, tag="#ABC", role="captain")
    post(owner, url, "add", 422, roster=1, tag="#ABC-", role="captain")
    post(owner, url, "add", 422, roster=1, tag="#ABC", role="admin")
    post(owner, url, "add", roster=1, staff="Coach X", role="coach")
    post(owner, url, "add", 409, roster=1, staff="coach x", role="coach")
    post(owner, url, "add", 422, roster=1, staff="Staff", role="starter")
    post(owner, url, "role", roster=1, member=1, role="captain")
    assert "Capitaine" in guest.get(team).text and "Coach X" in guest.get(team).text
    assert "Données indisponibles" in guest.get(team).text
    main.app.state.collector._latest["#ABC"] = CollectionResult(
        profile=dict(name="Soleil", trophies=123, rankedRankName="Gold I",
                     brawlers=[{"prestigeLevel": 4}]), fetched_at=datetime.now(timezone.utc))
    html = guest.get(team).text
    for phrase in ("Soleil", "123 trophées", "Prestige 4", "Classé ·", "Collecte du"):
        assert phrase in html
    post(owner, url, "request", roster=1, member=1)
    post(owner, url, "request", 409, roster=1, member=1)
    assert "Demande en attente" in owner.get(team).text
    assert "Demande en attente" not in guest.get(team).text
    post(owner, url, "add", roster=1, tag="2abc123", role="starter")
    post(owner, url, "request", 409, roster=1, member=3)
    monkeypatch.setattr(esport, "MAX_REQUESTS", 1)
    post(owner, url, "add", roster=1, tag="XYZ", role="substitute")
    post(owner, url, "request", 429, roster=1, member=4)
    other = post(owner, url, "create_roster", name="Académie")
    post(owner, url, "add", roster=2, tag="ABC", role="substitute")
    post(owner, url, "remove", 404, roster=2, member=1)
    post(owner, url, "remove", roster=2, member=5)
    assert "#ABC" not in owner.get(other).text
    post(owner, url, "add", roster=2, tag="ABC", role="substitute")
    assert "#ABC" in owner.get(other).text
    post(owner, url, "archive_roster", roster=2)
    post(owner, url, "remove", 404, roster=2, member=6)
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "abc")
    for client in (guest, owner):
        page = client.get(team)
        assert "#ABC" not in page.text and "Soleil" not in page.text
    post(owner, url, "request", 404, roster=1, member=1)
    post(owner, url, "add", 422, roster=1, tag="ABC", role="captain")
    assert not accounts.read_primary_tags(archive_path) and not calls


def test_admin_only_readonly_and_audit(space, archive_path, monkeypatch):
    guest, owner, url, team, calls = space
    configure_umami(monkeypatch)
    admin = login(archive_path, "Global")
    post(owner, url, "add", roster=1, tag="ABC", role="starter")
    post(owner, url, "request", roster=1, member=1)
    post(owner, url, "invite", username="Global")
    for path in ("/admin/esport", "/admin/esport/1"):
        assert guest.get(path, follow_redirects=False).status_code == 303
        assert owner.get(path).status_code == 403
    assert owner.post("/admin/esport", data={}).status_code == 403
    user = set_admin(archive_path, "Global", enabled=True)
    assert admin.get(team).status_code == 404
    post(admin, url, "archive", 404)
    assert admin.post("/admin/esport/1", data={"action": "archive"}).status_code == 405
    assert admin.post("/admin/esport", data={"query": "ABC"}).status_code == 403
    post(admin, "/admin/esport", "archive", 422)
    result = admin.get("/admin/esport")
    assert result.status_code == 200 and result.context["extra"] == 1
    assert "Éclipse" in result.text and "brawl-analytics" not in result.text
    page = admin.get("/admin/esport/1")
    assert page.headers["cache-control"] == "no-store" and page.headers["referrer-policy"] == "no-referrer"
    assert "Owner" in page.text and "#ABC" in page.text and "Titulaire" in page.text
    assert 'name="action"' not in page.text and "En attente" in page.text
    assert admin.get("/admin/esport/999").status_code == 404
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "ABC")
    assert "#ABC" not in admin.get("/admin/esport/1").text
    assert admin.get("/admin/esport").context["unique"] == 0
    assert admin.get("/admin/esport").context["extra"] == 0
    set_admin(archive_path, "Global", enabled=False)
    assert admin.get("/admin/esport/1").status_code == 403
    with closing(sqlite3.connect(archive_path)) as db:
        rows = db.execute("SELECT actor_id,org_id,event FROM esport_audit").fetchall()
        assert (user, 1, "admin_summary") in rows and (user, 1, "admin_detail") in rows
        assert (owner.session.account.id, 1, "invite") in rows
        assert "ABC" not in str(rows) and "Éclipse" not in str(rows)
    assert not calls


def test_admin_search_counts_and_pagination(space, archive_path):
    _, owner, url, _, _ = space
    admin = login(archive_path, "SiteAdmin")
    set_admin(archive_path, "SiteAdmin", enabled=True)
    post(owner, url, "invite", username="SiteAdmin")
    post(admin, "/esport", "accept", invite=1)
    post(owner, url, "create_roster", name="Bis")
    for rid in (1, 2):
        post(owner, url, "add", roster=rid, tag="ABC", role="starter")
        post(owner, url, "request", roster=rid, member=rid)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.executemany("""INSERT INTO esport_organizations(slug,name,description,region,links,visibility,
                       owner_id,created_at,updated_at) VALUES(?,?,'','','','public',1,1,1)""",
                       [(str(i), f"Ancien {i}") for i in range(22)])
        db.execute("UPDATE esport_organizations SET archived_at=2 WHERE id=2")
    def search(**kwargs):
        return admin.post("/admin/esport", data=dict(csrf_token=admin.session.csrf_token, **kwargs))
    page = search()
    assert page.context["pages"] == 2 and page.context["unique"] == page.context["multiple"] == 1
    assert page.context["totals"]["pending"] == 2 and page.context["extra"] == 1
    assert page.context["totals"]["archives"] == 1 and page.context["totals"]["inactive"] == 21
    assert len(search(state="anomaly", page=2).context["organizations"]) == 1
    assert search(query="ÉCLI", visibility="private", state="pending").context["total"] == 1
    assert search(query="#abc").context["total"] == 1
    assert search(query="' OR 1=1 --").context["total"] == 0
    assert search(state="bad").status_code == search(page=-2).status_code == 422
    assert search(visibility="public", state="archived").context["total"] == 1
    detail = admin.get("/admin/esport/1")
    assert "Multiple" in detail.text and detail.context["admins"][0]["username"] == "SiteAdmin"
    accounts.save_primary_profile(archive_path, admin.session.token, "#ABC", "X")
    assert search().context["extra"] == 0
    post(owner, url, "archive")
    assert search().context["unique"] == 0
    assert "#ABC" in admin.get("/admin/esport/1").text


def test_sqlite_concurrent_changes(space, archive_path):
    _, owner, url, _, _ = space
    def add(_):
        try:
            esport.change(archive_path, owner.session, url.split("/")[-1],
                          dict(action="add", tag="TAG", role="starter", roster="1"))
            return True
        except sqlite3.IntegrityError:
            return False
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(add, range(5))) == 1
    with closing(sqlite3.connect(archive_path)) as db:
        assert db.execute("SELECT COUNT(*) FROM esport_members").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM esport_audit WHERE event='add'").fetchone()[0] == 1


@pytest.mark.parametrize("quarantine", [False, True])
def test_migration_backup_and_restore(space, archive_path, tmp_path, quarantine):
    _, owner, url, _, _ = space
    login(archive_path, "Second")
    post(owner, url, "invite", username="Second")
    post(owner, url, "add", roster=1, role="captain", tag="ABC")
    save_battles(archive_path, "ABC", [])
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        esport.migrate(db)
        esport.migrate(db)
        assert verify_esport(db)
    snapshot = tmp_path / "restore.sqlite3"
    backup_database(archive_path, snapshot)
    verify_database(snapshot, quarantine=True)
    prepare_restored_database(snapshot, quarantine=quarantine)
    with closing(sqlite3.connect(snapshot)) as db, db:
        assert db.execute("SELECT revoked_at FROM esport_invites").fetchone()[0]
        assert db.execute("SELECT player_tag FROM esport_members").fetchone() == ("#ABC",)
        assert db.execute("SELECT COUNT(*) FROM brawliprout_sessions").fetchone() == (0,)
        assert (db.execute("SELECT owner_id FROM esport_organizations").fetchone()[0] is None) == quarantine
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        db.execute("DROP INDEX esport_player")
    for mode in (False, True):
        with pytest.raises(InvalidBackup, match="Esport"):
            verify_database(snapshot, quarantine=mode)


def test_first_visit_and_migration_from_existing_database(client_factory, archive_path):
    guest, calls = client_factory()
    assert guest.get("/esport").status_code == 200 and not archive_path.exists()
    admin = login(archive_path, "SiteAdmin")
    accounts.save_primary_profile(archive_path, admin.session.token, "#XYZ", "Photo")
    save_battles(archive_path, "XYZ", [{"battleTime": "20261205T142530.000Z"}])
    set_admin(archive_path, "SiteAdmin", enabled=True)
    verify_database(archive_path, quarantine=True)
    page = admin.get("/admin/esport")
    assert page.status_code == 200 and page.context["total"] == 0
    assert "Aucune organisation" in page.text and "Privées" in page.text
    verify_database(archive_path, quarantine=True)
    assert accounts.read_primary_tags(archive_path) == {"#XYZ"}
    with closing(sqlite3.connect(archive_path)) as db:
        assert db.execute("SELECT COUNT(*) FROM battles").fetchone()[0] == 1
        assert verify_esport(db)
    assert not calls


def test_owner_erasure_freezes_access_and_audit_failure_blocks_read(space, archive_path):
    guest, owner, url, _, _ = space
    admin = login(archive_path, "SiteAdmin")
    post(owner, url, "edit", name="Éclipse", visibility="public")
    post(owner, url, "invite", username="SiteAdmin")
    post(admin, "/esport", "accept", invite=1)
    set_admin(archive_path, "SiteAdmin", enabled=True)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("DELETE FROM brawliprout_accounts WHERE id=?", (owner.session.account.id,))
    assert guest.get(url).status_code == admin.get(url).status_code == 404
    post(admin, url, "create_roster", 404, name="Test")
    assert "Sans propriétaire" in admin.get("/admin/esport").text
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("DROP TABLE esport_audit")
    for path in ("/admin/esport", "/admin/esport/1"):
        page = admin.get(path)
        assert page.status_code == 503 and "Éclipse" not in page.text


def test_invitation_race_and_account_scope(space, archive_path):
    from fastapi import HTTPException
    _, owner, url, _, _ = space
    guest = login(archive_path, "Invited")
    post(owner, url, "invite", username="Invited")

    def accept(_):
        try:
            esport.change(archive_path, guest.session, None, dict(action="accept", invite="1", confirm="yes"))
            return 303
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(accept, range(2))) == [303, 409]
    accounts.end_session(archive_path, guest.session.token)
    with pytest.raises(HTTPException) as exc:
        esport.change(archive_path, guest.session, url.split("/")[-1], dict(action="create_roster", name="X"))
    assert exc.value.status_code == 403


def test_history_and_candidate_key(space, archive_path, monkeypatch):
    from app.esport_history import common_candidate, history, players_at
    _, owner, url, _, _ = space
    for tag in ("ABC", "DEF"):
        post(owner, url, "add", tag=tag, role="starter", roster=1)
    post(owner, url, "remove", roster=1, member=1)
    with closing(sqlite3.connect(archive_path)) as db, db:
        db.execute("UPDATE esport_members SET joined_at=1,left_at=CASE WHEN id=1 THEN 100 END")
        intervals = list(history(db, 1, 1))
        assert not list(history(db, 2, 1))
    assert players_at(intervals, 100) == {"#DEF"}
    entry = dict(battleTime="1970-01-01T00:01:00Z", event={"id": 10},
                 battle=dict(mode="gemGrab", teams=[[{"tag": "#ABC"}, {"tag": "#DEF"}]]))
    key = common_candidate(entry, "#ABC", intervals)
    assert key and key == common_candidate(entry, "#DEF", intervals)
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "DEF")
    assert common_candidate(entry, "#ABC", intervals) is None
