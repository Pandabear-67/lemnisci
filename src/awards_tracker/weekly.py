"""The weekly ranking: refresh the stats, re-rank, and record who moved.

Runs every Sunday. It is safe to run again: a week that already has a ranking
is left alone, so the scheduled task can simply retry until one succeeds.
"""

import logging
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import config, features, ingest, predict, store

log = logging.getLogger(__name__)


def week_start(day: date) -> date:
    """The Sunday on or before a day."""
    return day - timedelta(days=(day.weekday() + 1) % 7)


def rankings(season: int) -> list[Path]:
    """This season's saved weekly rankings, oldest first."""
    return sorted((config.RANKINGS / str(season)).glob("*.parquet"))


def add_movement(current: pd.DataFrame, previous: pd.DataFrame | None) -> pd.DataFrame:
    """Add last week's rank and share. Empty for players who were not ranked."""
    if previous is None:
        return current.assign(previous_rank=pd.array([pd.NA] * len(current), "Int64"),
                              previous_share=float("nan"))
    last = previous[["award", "player_id", "rank", "vote_share"]].rename(
        columns={"rank": "previous_rank", "vote_share": "previous_share"})
    out = current.merge(last, on=["award", "player_id"], how="left", validate="one_to_one")
    return out.astype({"previous_rank": "Int64"})


def run(today: date | None = None, force: bool = False) -> pd.DataFrame | None:
    """Publish this week's ranking. Returns None when there is nothing to publish."""
    today = today or date.today()
    season = config.current_season(today)
    saved = rankings(season)
    latest = pd.read_parquet(saved[-1]) if saved else None
    if latest is not None and not force:
        if date.fromisoformat(latest["published"].iloc[0]) >= week_start(today):
            log.info("This week's ranking is already published")
            return None

    ingest.refresh(season)
    if not store.exists("player_seasons", season):
        log.info("%s has not started yet", config.season_label(season))
        return None
    features.build()
    current = predict.run()
    day = current["date"].iloc[0]
    if latest is not None and latest["date"].iloc[0] == day and not force:
        log.info("No games since the last ranking")
        return None

    # A forced re-run replaces its own file, so compare with the one before it.
    earlier = [path for path in saved if path.stem < day]
    previous = pd.read_parquet(earlier[-1]) if earlier else None
    result = add_movement(current, previous).assign(published=today.isoformat())
    store.replace(config.RANKINGS / str(season) / f"{day}.parquet",
                  lambda p: result.to_parquet(p, index=False))
    log.info("Published the ranking for games through %s", day)
    return result
