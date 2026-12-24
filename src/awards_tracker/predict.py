"""The chosen model: trained once a year, then only loaded to rank the live season.

See notebooks/02_model_comparison.ipynb for why it is the linear model and
where these settings come from.
"""

import json

import numpy as np
import pandas as pd

from . import config, features, store
from .evaluation import VALIDATION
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


def train() -> int:
    """Fit on every voted season and save. Run once a year, after new votes are added."""
    df = pd.read_parquet(config.FEATURES)
    models = {award: fit(award, df).to_dict() for award in features.AWARDS}
    through = int(features.training("mvp", df)["season"].max())
    text = json.dumps({"trained_through": through, "models": models}, indent=1)
    store.replace(config.MODEL, lambda p: p.write_text(text, encoding="utf-8"))
    record = json.dumps(track_record(df), ensure_ascii=False, indent=1)
    store.replace(config.TRACK_RECORD, lambda p: p.write_text(record, encoding="utf-8"))
    return through


def track_record(df: pd.DataFrame) -> dict[str, list[dict]]:
    """Our final pick against the real winner, using a model of earlier seasons only.

    Starts at the validation seasons: the settings were tuned on the ones before.
    """
    record = {}
    for award in features.AWARDS:
        voted, target = features.training(award, df), f"{award}_points_pct"
        record[award] = []
        for season in range(min(VALIDATION), int(voted["season"].max()) + 1):
            now = voted[voted["season"] == season]
            model = fit(award, df[df["season"] < season])
            order = now.iloc[np.argsort(-model.predict(now), kind="stable")].reset_index()
            winner = int(order[target].idxmax())
            record[award].append({
                "season": config.season_label(season), "pick": order["player_name"][0],
                "winner": order["player_name"][winner], "winner_rank": winner + 1})
    return record


def load() -> dict[str, Linear]:
    if not config.MODEL.exists():
        raise FileNotFoundError(f"No saved model at {config.MODEL}; run `awards train`")
    saved = json.loads(config.MODEL.read_text(encoding="utf-8"))
    return {award: Linear.from_dict(model) for award, model in saved["models"].items()}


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


def predict(award: str, df: pd.DataFrame, model: Linear) -> pd.DataFrame:
    """Rank the latest season's candidates by predicted share of the vote.

    `can_reach_65` is a warning, not a filter: our count of qualifying games is
    close to the league's but not official.
    """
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
    models = load()
    df = pd.read_parquet(config.FEATURES)
    season = int(df["season"].max())
    day = store.read("player_games", season)["game_date"].max().date().isoformat()
    result = pd.concat([predict(a, df, models[a]) for a in features.AWARDS], ignore_index=True)
    result.insert(0, "date", day)
    store.replace(config.PREDICTIONS / str(season) / f"{day}.parquet",
                  lambda p: result.to_parquet(p, index=False))
    return result
