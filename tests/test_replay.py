from datetime import date

import numpy as np
import pandas as pd
import pytest

from awards_tracker import predict, replay, website

POINTS = [{"played": p, "name": str(p), "awards": {}} for p in (0.36, 0.55, 0.70, 0.80, 1.0)]


@pytest.mark.parametrize("played, expected", [
    (0.10, 0), (0.355, 0), (0.50, 0), (0.55, 1), (0.72, 2), (0.85, 3), (1.0, 4)])
def test_the_point_follows_the_season(played, expected):
    assert replay.current_point(POINTS, played) == expected


def test_cutoff_counts_games_not_days():
    games = pd.DataFrame({"game_id": [1, 1, 2, 3, 4],
                          "game_date": pd.to_datetime(["2020-01-01"] * 2 + ["2020-01-02", "2020-03-01", "2020-03-02"])})
    assert replay.cutoff(games, 0.5) == date(2020, 1, 2)


def test_outcome_places_the_winner():
    pool = pd.DataFrame({"player_id": [1, 2, 3], "player_name": ["A", "B", "C"]})
    scores = np.array([0.1, 0.9, 0.5])
    assert replay.outcome(pool, scores, 3) == {"pick": "B", "winner_rank": 2}
    assert replay.outcome(pool, scores, 99) == {"pick": "B", "winner_rank": None}


def test_track_record_counts_and_current_point():
    seasons = [{"winner_rank": r} for r in (1, 3, 4, None)]
    record = [{**p, "awards": {"mvp": seasons}} for p in POINTS]
    live = pd.DataFrame({"team_id": [1, 1, 2], "team_games": [58, 58, 59]})
    result = website.track_record(record, live)
    assert result["now"] == 2 and predict.SEASON_GAMES == 82
    assert (result["points"][0]["awards"]["mvp"]["won"], result["points"][0]["awards"]["mvp"]["top3"]) == (1, 2)
