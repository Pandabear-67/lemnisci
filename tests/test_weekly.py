import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from awards_tracker import config, features, ingest, models, predict, store, weekly
from awards_tracker.client import FetchError


def test_week_starts_on_sunday():
    assert weekly.week_start(date(2026, 12, 27)) == date(2026, 12, 27)
    assert weekly.week_start(date(2027, 1, 2)) == date(2026, 12, 27)


def test_saved_model_predicts_exactly_the_same():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({c: rng.normal(size=60) for c in models.CORE["roy"]}).assign(season=1)
    votes = pd.Series(models.softmax_by_group(df["pts_pg_z"].to_numpy(), np.zeros(60, int)))
    model = models.Linear("roy", l2=0.1).fit(df, votes)
    again = models.Linear.from_dict(json.loads(json.dumps(model.to_dict())))
    np.testing.assert_array_equal(again.predict(df), model.predict(df))


@pytest.fixture
def league(monkeypatch, tmp_path):
    """A fake league whose ranking and last game day can be changed."""
    state = {"day": "2026-12-26", "order": [1, 2, 3], "refreshes": 0, "fail": False}

    def refresh(season):
        state["refreshes"] += 1
        if state["fail"]:
            raise FetchError("down")

    def ranked():
        ids = state["order"]
        return pd.DataFrame({"date": state["day"], "award": "mvp", "player_id": ids,
                             "rank": range(1, len(ids) + 1), "vote_share": 0.3})

    monkeypatch.setattr(config, "RANKINGS", tmp_path)
    monkeypatch.setattr(ingest, "refresh", refresh)
    monkeypatch.setattr(store, "exists", lambda *a: True)
    monkeypatch.setattr(features, "build", lambda: None)
    monkeypatch.setattr(predict, "run", ranked)
    return state


def test_movement_between_weeks(league):
    first = weekly.run(date(2026, 12, 27))
    assert first["previous_rank"].isna().all()
    league.update(day="2027-01-02", order=[2, 1, 4])
    second = weekly.run(date(2027, 1, 3)).set_index("player_id")["previous_rank"]
    assert second[2] == 2 and second[1] == 1 and pd.isna(second[4])


def test_only_one_ranking_per_week(league):
    assert weekly.run(date(2026, 12, 27)) is not None
    league["day"] = "2026-12-27"  # Sunday's own games finish before the next retry
    assert weekly.run(date(2026, 12, 27)) is None
    assert league["refreshes"] == 1
    assert len(weekly.rankings(2027)) == 1


def test_retries_after_a_failure(league):
    league["fail"] = True
    with pytest.raises(FetchError):
        weekly.run(date(2026, 12, 27))
    league["fail"] = False
    assert weekly.run(date(2026, 12, 27)) is not None


def test_nothing_published_without_new_games(league):
    weekly.run(date(2026, 12, 27))
    assert weekly.run(date(2027, 1, 3)) is None


def test_forced_rerun_compares_with_the_week_before(league):
    weekly.run(date(2026, 12, 27))
    league.update(day="2027-01-02", order=[2, 1, 3])
    weekly.run(date(2027, 1, 3))
    again = weekly.run(date(2027, 1, 3), force=True).set_index("player_id")
    assert again.loc[2, "previous_rank"] == 2
