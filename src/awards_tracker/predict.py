"""The chosen model, fitted on every voted season, applied to the live one.

See notebooks/02_model_comparison.ipynb for why it is the linear model and
where these settings come from.
"""

import numpy as np
import pandas as pd

from . import config, features, store
from .models import Linear

SETTINGS = {
    "mvp": {"features": "core", "l2": 0.3},
    "dpoy": {"features": "all", "l2": 0.3},
    "roy": {"features": "all", "l2": 1.0},
}
# Points per ballot place, in use since 2003.
BALLOTS = {"mvp": (10, 7, 5, 3, 1), "dpoy": (5, 3, 1), "roy": (5, 3, 1)}
SEASON_GAMES = 82
REQUIRED_GAMES = 65  # MVP and DPOY only, since 2023-24


def fit(award: str, df: pd.DataFrame) -> Linear:
    past = features.training(award, df)
    return Linear(award, **SETTINGS[award]).fit(past, past[f"{award}_points_pct"])


def limit_to_ballot(shares: np.ndarray, ballot: tuple[int, ...]) -> np.ndarray:
    """Keep shares within what ballots allow; the ranking does not change.

    Even a unanimous MVP gets only 10 of each ballot's 26 points, and the top two
    at most 17. Anything above that is passed down in proportion.
    """
    if len(shares) < len(ballot):
        return shares
    limits = np.cumsum(ballot) / sum(ballot)
    order = np.argsort(-shares, kind="stable")
    ranked, used = shares[order] / shares.sum(), 0.0
    for place, limit in enumerate(limits[:-1]):
        excess = ranked[place] - (limit - used)
        below = ranked[place + 1:].sum()
        if excess > 0 and below > 0:
            ranked[place] -= excess
            ranked[place + 1:] *= 1 + excess / below
        used += ranked[place]
    out = np.empty_like(ranked)
    out[order] = ranked
    return out


def predict(award: str, df: pd.DataFrame, model: Linear | None = None) -> pd.DataFrame:
    """Rank the latest season's candidates by predicted share of the vote.

    `can_reach_65` is a warning, not a filter: our count of qualifying games is
    close to the league's but not official.
    """
    model = model or fit(award, df)
    live = features.candidates(award, df[df["season"] == df["season"].max()])
    remaining = (SEASON_GAMES - live["team_games"]).clip(lower=0)
    out = live[["season", "player_id", "player_name", "team_abbreviation", "gp"]].assign(
        award=award,
        vote_share=limit_to_ballot(model.shares(live), BALLOTS[award]),
        can_reach_65=(award == "roy") | (live["qualifying_games"] + remaining >= REQUIRED_GAMES),
    )
    out = out.sort_values("vote_share", ascending=False, ignore_index=True)
    out.insert(0, "rank", out.index + 1)
    return out


def run() -> pd.DataFrame:
    """Predict all three awards and save the result under the data's date."""
    df = pd.read_parquet(config.FEATURES)
    season = int(df["season"].max())
    day = store.read("player_games", season)["game_date"].max().date().isoformat()
    result = pd.concat([predict(a, df) for a in features.AWARDS], ignore_index=True)
    result.insert(0, "date", day)
    store.replace(config.PREDICTIONS / str(season) / f"{day}.parquet",
                  lambda p: result.to_parquet(p, index=False))
    return result
