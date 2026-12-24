"""Season-based splits and ranking metrics shared by every model.

70/15/15 by season, in time order: players in one season compete for the same
votes, so a season is never divided, and models never see the future.

TRAIN       fits models; settings are tuned by cross-validation inside it
VALIDATION  compares the tuned models and shows over- or underfitting
TEST        scored once, after the model has been chosen
"""

from collections.abc import Callable

import numpy as np
import pandas as pd

TRAIN = range(1997, 2018)
VALIDATION = range(2018, 2023)
TEST = range(2023, 2027)
TUNING_FOLDS = range(2007, 2018)  # each predicted from the training seasons before it
METRICS = ["ndcg5", "winner", "winner_top3", "top5_overlap"]


def score_season(scores: np.ndarray, votes: np.ndarray) -> dict[str, float]:
    """Compare one season's predicted ranking with its votes (share of points).

    ndcg5         quality of the top five, weighted by votes received; 1 is perfect
    winner        did we pick the winner?
    winner_top3   was the winner in our top three?
    top5_overlap  how much of the real top five we listed
    """
    order = np.argsort(-scores, kind="stable")
    ideal = np.sort(votes)[::-1]
    discount = 1 / np.log2(np.arange(2, 7))
    top = votes[order][:5]
    size = min(5, int((votes > 0).sum()))  # some ROY seasons had two or three vote-getters
    real = set(np.argsort(-votes, kind="stable")[:size])
    return {
        "ndcg5": float((top * discount[: len(top)]).sum() / (ideal[:5] * discount[: len(top)]).sum()),
        "winner": float(votes[order[0]] == ideal[0]),
        "winner_top3": float((votes[order[:3]] == ideal[0]).any()),
        "top5_overlap": len(real & set(order[:5])) / size,
    }


def score(df: pd.DataFrame, scores: np.ndarray, target: str) -> pd.DataFrame:
    rows = {
        season: score_season(scores[index], df[target].to_numpy()[index])
        for season, index in df.groupby("season").indices.items()
    }
    return pd.DataFrame.from_dict(rows, orient="index")[METRICS]


def fit_and_score(model, df: pd.DataFrame, target: str, train, unseen):
    """Fit on some seasons; return per-season scores on those and on unseen ones."""
    train, unseen = df[df["season"].isin(train)], df[df["season"].isin(unseen)]
    model.fit(train, train[target])
    return tuple(score(part, model.predict(part), target) for part in (train, unseen))


def cross_validate(make_model: Callable[[], object], df: pd.DataFrame, target: str) -> pd.DataFrame:
    """Score each tuning fold with a model fitted only on earlier seasons."""
    return pd.concat([
        fit_and_score(make_model(), df, target, range(min(TRAIN), season), [season])[1]
        for season in TUNING_FOLDS
    ])
