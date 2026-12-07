from app.accounts import create_account, read_account
from app.prestige_goals import mark_reached_goals, read_prestige_goals, remove_prestige_goal, save_prestige_goal
from app.skin_collection import SkinStatus, read_skin_collection, save_profile_skins, set_manual_skin

COLT, ROCKSTAR_COLT = 16000001, 29000002
MATHIS, JADE = "#MATHIS", "#8JADE"


def _account_id(path, username):
    session = create_account(path, username, "phrase-secrète-pour-tests")
    return read_account(path, session).id


def test_goals_belong_to_an_account_and_tag_without_moving_old_goals(archive_path):
    save_prestige_goal(archive_path, MATHIS, COLT, "COLT", 8)
    first = _account_id(archive_path, "Mathis")
    second = _account_id(archive_path, "Camille")
    assert read_prestige_goals(archive_path, MATHIS, account_id=first) == []
    assert read_prestige_goals(archive_path, MATHIS, account_id=second) == []
    save_prestige_goal(archive_path, MATHIS, COLT, "COLT", 2, account_id=first)
    save_prestige_goal(archive_path, MATHIS, COLT, "COLT", 3, account_id=second)
    save_prestige_goal(archive_path, JADE, COLT, "COLT", 2, account_id=first)

    profile = {"brawlers": [{"id": COLT, "prestigeLevel": 2}]}
    mark_reached_goals(archive_path, MATHIS, profile, account_goals=True)
    goal = read_prestige_goals(archive_path, MATHIS, account_id=first)[0]
    assert goal.target_prestige == 2 and goal.reached
    assert not read_prestige_goals(archive_path, MATHIS, account_id=second)[0].reached
    assert not read_prestige_goals(archive_path, JADE, account_id=first)[0].reached

    remove_prestige_goal(archive_path, MATHIS, COLT, account_id=first)
    assert read_prestige_goals(archive_path, MATHIS, account_id=first) == []
    assert read_prestige_goals(archive_path, MATHIS, account_id=second)[0].target_prestige == 3
    assert read_prestige_goals(archive_path, MATHIS)[0].target_prestige == 8


def test_only_skin_observations_are_shared_and_old_declarations_are_kept(archive_path):
    set_manual_skin(archive_path, MATHIS, ROCKSTAR_COLT, owned=True)
    first = _account_id(archive_path, "Mathis")
    second = _account_id(archive_path, "Camille")
    assert read_skin_collection(archive_path, MATHIS, account_id=first) == {}
    set_manual_skin(archive_path, MATHIS, ROCKSTAR_COLT, owned=True, account_id=first)
    set_manual_skin(archive_path, MATHIS, ROCKSTAR_COLT, owned=True, account_id=first)
    assert read_skin_collection(archive_path, MATHIS, account_id=second) == {}
    assert read_skin_collection(archive_path, JADE, account_id=first) == {}

    profile = {"tag": MATHIS, "brawlers": [{"id": COLT, "skin": {"id": ROCKSTAR_COLT}}]}
    save_profile_skins(archive_path, MATHIS, profile)
    assert read_skin_collection(archive_path, MATHIS, account_id=first) == {ROCKSTAR_COLT: SkinStatus(True, True)}
    assert read_skin_collection(archive_path, MATHIS, account_id=second) == {ROCKSTAR_COLT: SkinStatus(False, True)}

    set_manual_skin(archive_path, MATHIS, ROCKSTAR_COLT, owned=False, account_id=first)
    assert read_skin_collection(archive_path, MATHIS, account_id=first) == {ROCKSTAR_COLT: SkinStatus(False, True)}
    assert read_skin_collection(archive_path, MATHIS) == {ROCKSTAR_COLT: SkinStatus(True, True)}
