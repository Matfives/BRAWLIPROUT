import pytest

from app.sqlite_backup import backup_database, prepare_restored_database
from scripts.backup_test_fixture import check_database, seed_security
from scripts.check_backup_systemd import check_runtime
from scripts.check_docker_beta import LEGACY_USERNAME, PASSWORD, PLAYER_TAG, SEED, USERNAME


def test_docker_fixture_checks_real_security_rows_in_both_restore_modes(archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_DB_PATH", str(archive_path))
    monkeypatch.setenv("BRAWL_API_TOKEN", "")
    monkeypatch.setenv("BRAWL_EMAIL_CODE_SECRET", "")
    exec(SEED, {})
    seed_security(archive_path, USERNAME, LEGACY_USERNAME, PASSWORD)
    fixture_args = (USERNAME, LEGACY_USERNAME, PASSWORD, PLAYER_TAG)
    check_database(archive_path, "source", *fixture_args)

    for mode in ("restored", "quarantine"):
        copy = archive_path.with_name(f"{mode}.sqlite3")
        backup_database(archive_path, copy)
        prepare_restored_database(copy, quarantine=mode == "quarantine")
        check_database(copy, mode, *fixture_args)

    check_database(archive_path, "source", *fixture_args)


@pytest.mark.parametrize(("project", "volume"), [
    ("brawliprout-prod", "brawliprout-prod_data"),
    ("brawliprout-beta-1234abcdef56", "brawliprout-prod_data"),
])
def test_temporary_systemd_units_reject_production_sources(project, volume):
    with pytest.raises(ValueError, match="projet Compose fictif"):
        check_runtime(project, volume)
