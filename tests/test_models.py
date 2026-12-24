import numpy as np
import pandas as pd
import pytest

from awards_tracker import evaluation as ev
from awards_tracker import models, predict


def test_splits_are_in_order_and_do_not_overlap():
    seasons = [*ev.TRAIN, *ev.VALIDATION, *ev.TEST]
    assert seasons == list(range(1997, 2027))
    assert set(ev.TUNING_FOLDS) < set(ev.TRAIN)


def test_metrics():
    votes = np.array([0.6, 0.3, 0.1, 0, 0, 0, 0])
    assert set(ev.score_season(votes, votes).values()) == {1.0}
    worst = ev.score_season(-votes, votes)
    assert worst["winner"] == 0 and worst["ndcg5"] < 0.1
    swapped = ev.score_season(np.array([2, 3, 1, 0, 0, 0, 0]), votes)
    assert swapped["winner"] == 0 and swapped["winner_top3"] == 1 and 0.7 < swapped["ndcg5"] < 1


def test_co_winners_both_count():
    votes = np.array([0.5, 0.5, 0, 0])
    assert ev.score_season(np.array([0, 1, 0, 0]), votes)["winner"] == 1


def test_cross_validation_never_trains_on_the_future():
    df = pd.DataFrame({"season": np.repeat(range(1997, 2027), 2), "y": [1.0, 0.0] * 30})
    seen = []

    class Spy:
        def fit(self, df, votes):
            seen.append(df["season"].max())
            return self

        def predict(self, df):
            return np.arange(len(df))

    ev.cross_validate(Spy, df, "y")
    assert seen == [s - 1 for s in ev.TUNING_FOLDS]


def test_softmax_sums_to_one_per_season():
    shares = models.softmax_by_group(np.array([1.0, 2, 500, 3, 1]), np.array([0, 0, 0, 1, 1]))
    assert shares[:3].sum() == pytest.approx(1) and shares[3:].sum() == pytest.approx(1)


def test_linear_model_learns_the_stat_that_wins_votes():
    pytest.importorskip("scipy")
    rng = np.random.default_rng(0)
    df = pd.DataFrame({c: rng.normal(size=400) for c in models.CORE["mvp"]})
    df["season"] = np.repeat(range(20), 20)
    votes = pd.Series(models.softmax_by_group(5 * df["pie_z"].to_numpy(), df["season"].to_numpy()))
    model = models.Linear("mvp", l2=0.01).fit(df, votes)
    assert models.CORE["mvp"][int(np.argmax(model.weights))] == "pie_z"
    assert model.shares(df)[:20].sum() == pytest.approx(1)
    total = model.contributions(df).sum(axis=1).to_numpy()
    np.testing.assert_allclose(total, model.predict(df))


def test_65_game_warning_applies_to_mvp_not_roy():
    class Fixed:
        def shares(self, df):
            return np.array([0.7, 0.3])

    df = pd.DataFrame({"season": 2027, "player_id": [1, 2], "player_name": "x", "team_abbreviation": "X",
                       "gp": 30, "mpg": 30.0, "games_share": 0.6, "is_rookie": True,
                       "team_games": 50, "qualifying_games": [32, 33]})
    assert predict.predict("mvp", df, Fixed())["can_reach_65"].tolist() == [False, True]
    assert predict.predict("roy", df, Fixed())["can_reach_65"].all()


def test_shares_respect_the_ballot():
    ballot = (5, 3, 1)
    limited = predict.limit_to_ballot(np.array([0.02, 0.94, 0.03, 0.01]), ballot)
    assert limited.sum() == pytest.approx(1)
    assert limited[1] == pytest.approx(5 / 9) and limited[2] <= 3 / 9 + 1e-9
    assert np.argsort(-limited).tolist() == [1, 2, 0, 3]
    possible = np.array([0.4, 0.3, 0.2, 0.1])
    np.testing.assert_allclose(predict.limit_to_ballot(possible, ballot), possible)


def test_model_uses_training_columns_in_order_and_rejects_missing_ones():
    rng = np.random.default_rng(0)
    df = pd.DataFrame(rng.normal(size=(40, 3)), columns=["a", "b", "c"]).assign(season=np.repeat([1, 2], 20))
    votes = pd.Series(models.softmax_by_group(df["a"].to_numpy(), np.repeat([0, 1], 20)))
    model = models.Linear("dpoy", features="all", l2=0.1).fit(df, votes)
    shuffled = df[["season", "c", "a", "b"]].assign(extra=1.0)
    np.testing.assert_allclose(model.predict(shuffled), model.predict(df))
    with pytest.raises(KeyError):
        model.predict(df.drop(columns="b"))
