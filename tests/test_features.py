import pandas as pd
import pytest

from awards_tracker import features


def _tables():
    """Players 1-3 on one team over 2001-2002; 2002 has not been voted on."""
    rows = [(s, p) for s in (2001, 2002) for p in (1, 2, 3) if (s, p) != (2001, 3)]
    stats = pd.DataFrame(rows, columns=["season", "player_id"])
    stats["team_id"], stats["player_name"], stats["team_abbreviation"] = 9, "x", "XXX"
    for column in {*features.PER_GAME, *features.RATES}:
        stats[column] = stats["player_id"] * 1.0
    stats = stats.assign(age=25, gp=40, min=1200.0, team_count=1)
    stats.loc[0, ["fg3a", "fg3_pct"]] = 0.0
    seasons = pd.DataFrame({"season": [2001, 2002], "team_id": 9})
    games = stats[["season", "player_id"]].merge(pd.DataFrame({"min": [30, 18, 17, 16, 5]}), how="cross")
    return {
        "player_seasons": stats,
        "player_games": games,
        "standings": seasons.assign(wins=20, losses=20, conference_rank=1),
        "team_seasons": seasons.assign(**{c: 1.0 for c in features.TEAM}),
        "player_defended_shots": pd.DataFrame(
            {"season": [2002], "player_id": [1], "gp": [10], "d_fga": [100], "pct_plusminus": [-0.1]}),
        "player_hustle": pd.DataFrame(
            {"season": [2002], "player_id": [1], "gp": [10], **{c: [5] for c in features.HUSTLE}}),
        "players": pd.DataFrame(
            {"player_id": [1, 2, 3], "position": ["G", "F-C", None], "draft_number": [1, None, 3]}),
    }


@pytest.fixture
def table():
    votes = pd.DataFrame(
        [(2001, a, 1, 1, 90.0, 0.9) for a in features.AWARDS] + [(2001, "mvp", 2, 2, 30.0, 0.3)],
        columns=["season", "award", "rank", "player_id", "points_won", "share"],
    )
    return features.assemble(_tables(), votes).set_index(["season", "player_id"])


def test_unvoted_season_has_unknown_targets_not_zero(table):
    assert table.loc[(2001, 2), "dpoy_share"] == 0
    assert table.loc[2002][["mvp_share", "dpoy_share", "roy_share"]].isna().all(axis=None)
    assert table.loc[2001, "mvp_points_pct"].sum() == pytest.approx(1)


def test_history_uses_only_earlier_seasons(table):
    assert table.loc[(2001, 1), ["prev_mvp_share", "prior_mvp_wins"]].tolist() == [0, 0]
    assert table.loc[(2002, 1), ["prev_mvp_share", "prior_mvp_wins"]].tolist() == [0.9, 1]
    assert table.loc[(2002, 2), ["prev_mvp_share", "prior_mvp_wins"]].tolist() == [0.3, 0]


def test_votes_are_never_features(table):
    df = table.reset_index()
    assert not set(features.feature_columns(df)) & {*features.TARGETS, *features.IDS}


def test_features_do_not_depend_on_how_much_of_the_season_is_played():
    votes = pd.DataFrame([(2001, a, 1, 1, 90.0, 0.9) for a in features.AWARDS],
                         columns=["season", "award", "rank", "player_id", "points_won", "share"])
    full, half = _tables(), _tables()
    half["player_seasons"][["gp", "min", *features.PER_GAME]] /= 2
    half["standings"][["wins", "losses"]] //= 2
    for name in ("player_defended_shots", "player_hustle"):
        totals = ["gp", "d_fga"] if "shots" in name else ["gp", *features.HUSTLE]
        half[name] = half[name].astype({c: float for c in totals})
        half[name][totals] /= 2
    # Leave out 15-19 minute games: the rule allows two of them however long the season.
    half["player_games"] = half["player_games"].query("min >= 20 or min < 15")
    full["player_games"] = pd.concat([half["player_games"]] * 2)
    a, b = features.assemble(full, votes), features.assemble(half, votes)
    columns = features.feature_columns(a)
    pd.testing.assert_frame_equal(a[columns], b[columns])


def test_cleaning(table):
    assert pd.isna(table.loc[(2001, 1), "fg3_pct"])  # no attempts
    assert table.loc[(2001, 1), "qualifying_games"] == 3  # one full, two of three near
    assert table["is_rookie"].groupby("player_id").sum().tolist() == [1, 1, 1]
    assert table.loc[(2002, 1), "pts_saved_pg"] == pytest.approx(2)
    assert table.loc[(2002, 2), ["is_guard", "is_forward", "is_center"]].tolist() == [False, True, True]


def test_pools(table):
    df = table.reset_index()
    assert set(features.training("mvp", df)["season"]) == {2001}
    assert features.candidates("roy", df.query("season == 2002"))["player_id"].tolist() == [3]
