"""Past seasons replayed as they stood partway through: how far to trust a ranking.

Each season from 2006-07 on is predicted at five points by a model trained only
on earlier seasons, then compared with the final votes. Points are shares of the
season played, not dates, because 1999, 2012 and 2021 started late.
"""

import json
import logging
from datetime import date

import numpy as np
import pandas as pd

from . import config, datasets, features, ingest, predict, store

log = logging.getLogger(__name__)

FIRST = 2007
# share of the season played -> its usual date
POINTS = {0.36: "Christmas", 0.55: "Late January", 0.70: "Late February", 0.80: "Mid-March"}
FINAL = "Season's end"
SOURCES = {
    "player_seasons": (datasets.player_seasons, config.FIRST_STATS_SEASON),
    "team_seasons": (datasets.team_seasons, config.FIRST_STATS_SEASON),
    "player_defended_shots": (datasets.player_defended_shots, config.FIRST_DEFENDED_SHOTS_SEASON),
    "player_hustle": (datasets.player_hustle, config.FIRST_HUSTLE_SEASON),
}


def _table(name: str, point: float) -> str:
    return f"replay/{round(100 * point)}/{name}"


def cutoff(games: pd.DataFrame, point: float) -> date:
    """The day by which this share of the season's games had been played."""
    days = games.drop_duplicates("game_id")["game_date"].sort_values()
    return days.iloc[round(point * len(days)) - 1].date()


def download() -> None:
    """Fetch any missing tables for voted seasons. Safe to stop and restart."""
    last = int(pd.read_csv(config.AWARD_VOTES)["season"].max())
    for season in range(FIRST, last + 1):
        games = store.read("player_games", season)
        for point in POINTS:
            day = cutoff(games, point)
            for name, (fetcher, first_available) in SOURCES.items():
                table = _table(name, point)
                if season >= first_available and not store.exists(table, season):
                    df = ingest.check(fetcher(season, through=day), name, season)
                    store.write(df, table, season)
        log.info("%s ready", config.season_label(season))


def table_at(point: float, votes: pd.DataFrame, full: pd.DataFrame) -> pd.DataFrame:
    """The feature table as it stood at a point, with the final votes as targets."""
    tables = {name: store.read(_table(name, point)) for name in SOURCES}
    seasons = sorted(tables["team_seasons"]["season"].unique())
    games = store.read("player_games")
    tables["player_games"] = pd.concat([
        g[g["game_date"].dt.date <= cutoff(g, point)]
        for season, g in games.groupby("season") if season in seasons
    ])
    conference = store.read("standings")[["season", "team_id", "conference"]]
    table = tables["team_seasons"].rename(columns={"w": "wins", "l": "losses"})
    table = table[["season", "team_id", "wins", "losses", "w_pct"]].merge(
        conference, on=["season", "team_id"], validate="one_to_one")
    table["conference_rank"] = table.groupby(["season", "conference"])["w_pct"].rank(
        ascending=False, method="first")
    tables["standings"] = table.drop(columns="w_pct")
    tables["players"] = store.read("players")

    df = features.assemble(tables, votes)
    # These games start in 2007, so everyone would look like a rookie that year.
    rookies = pd.MultiIndex.from_frame(full.loc[full["is_rookie"], ["season", "player_id"]])
    df["is_rookie"] = pd.MultiIndex.from_frame(df[["season", "player_id"]]).isin(rookies)
    return df


def outcome(pool: pd.DataFrame, scores: np.ndarray, winner_id: int) -> dict:
    """Our pick, and where we had the real winner (None: not a candidate yet)."""
    ranked = pool.iloc[np.argsort(-scores, kind="stable")].reset_index()
    place = ranked.index[ranked["player_id"] == winner_id]
    return {"pick": ranked["player_name"][0],
            "winner_rank": int(place[0]) + 1 if len(place) else None}


def track_record() -> list[dict]:
    """For each point, every award's result in every replayed season."""
    votes, full = pd.read_csv(config.AWARD_VOTES), pd.read_parquet(config.FEATURES)
    last = int(votes["season"].max())
    full = full[full["season"] <= last]
    winners = votes[votes["rank"] == 1].drop_duplicates(["award", "season"]).set_index(
        ["award", "season"])
    models = {(award, season): predict.fit(award, full[full["season"] < season])
              for award in features.AWARDS for season in range(FIRST, last + 1)}
    record = []
    for point, name in [*POINTS.items(), (1.0, FINAL)]:
        table = full if point == 1.0 else table_at(point, votes, full)
        awards = {}
        for award in features.AWARDS:
            pool, awards[award] = features.training(award, table), []
            for season in range(FIRST, last + 1):
                now, winner = pool[pool["season"] == season], winners.loc[(award, season)]
                awards[award].append({
                    "season": config.season_label(season), "winner": winner["player_name"],
                    **outcome(now, models[award, season].predict(now), winner["player_id"])})
        record.append({"played": point, "name": name, "awards": awards})
    return record


def save() -> None:
    text = json.dumps(track_record(), ensure_ascii=False, indent=1)
    store.replace(config.TRACK_RECORD, lambda p: p.write_text(text, encoding="utf-8"))


def current_point(record: list[dict], played: float) -> int:
    """Which point a season has reached. Before the first one, the first is closest."""
    # A little slack: a Sunday ranking can fall a few games short of a point.
    reached = [i for i, point in enumerate(record) if played >= point["played"] - 0.01]
    return reached[-1] if reached else 0
