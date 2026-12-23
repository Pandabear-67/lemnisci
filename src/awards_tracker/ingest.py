"""Backfill finished seasons once; refresh the live season cheaply."""

import logging
from datetime import datetime, timezone

import pandas as pd

from . import config, datasets, store
from .client import FetchError

log = logging.getLogger(__name__)

# table -> (fetcher, first season available)
SEASON_TABLES = {
    "standings": (datasets.standings, config.FIRST_SEASON),
    "player_games": (datasets.player_games, config.FIRST_SEASON),
    "player_seasons": (datasets.player_seasons, config.FIRST_STATS_SEASON),
    "team_seasons": (datasets.team_seasons, config.FIRST_STATS_SEASON),
    "player_defended_shots": (
        datasets.player_defended_shots, config.FIRST_DEFENDED_SHOTS_SEASON),
    "player_hustle": (datasets.player_hustle, config.FIRST_HUSTLE_SEASON),
}
# Camera-tracking tables: a gap in these must not hold up the core stats.
TRACKING = ("player_defended_shots", "player_hustle")
KEYS = {
    "standings": ["team_id"],
    "player_games": ["player_id", "game_id"],
    "player_seasons": ["player_id"],
    "team_seasons": ["team_id"],
    "player_defended_shots": ["player_id"],
    "player_hustle": ["player_id"],
}


def check(df: pd.DataFrame, table: str, season: int) -> pd.DataFrame:
    """Refuse to overwrite good data with an empty or duplicated response."""
    if df.empty:
        raise FetchError(f"NBA.com returned no {table} for {season}")
    if df.duplicated(KEYS[table]).any():
        raise FetchError(f"NBA.com returned duplicate {table} rows for {season}")
    return df


def backfill(first: int, last: int, force: bool = False) -> int:
    """Download any missing season tables. Safe to interrupt and re-run."""
    fetched = 0
    if force or not store.exists("players"):
        store.write(datasets.players(last), "players")
    for season in range(first, last + 1):
        for table, (fetcher, first_available) in SEASON_TABLES.items():
            if season < first_available or (store.exists(table, season) and not force):
                continue
            store.write(check(fetcher(season), table, season), table, season)
            fetched += 1
        log.info("%s ready", config.season_label(season))
    return fetched


def in_sync(fresh: dict[str, pd.DataFrame]) -> bool:
    """NBA.com updates its tables separately; have they all counted the same games?

    Tracking tables only need to be present: they skip some games for good, so
    their totals never match exactly.
    """
    standings, games = fresh["standings"], fresh["player_games"]
    team_games = int(standings["wins"].sum() + standings["losses"].sum())
    return (
        set(fresh) == set(SEASON_TABLES)
        and team_games == 2 * games["game_id"].nunique()
        and team_games == int(fresh["team_seasons"]["gp"].sum())
        and len(games) == int(fresh["player_seasons"]["gp"].sum())
    )


def refresh(season: int, force: bool = False) -> bool:
    """Update the live season. Costs one request when no game has finished."""
    standings = datasets.standings(season)
    team_games = int(standings["wins"].sum() + standings["losses"].sum())
    if team_games == 0:
        log.info("%s has not started yet", config.season_label(season))
        return False

    state = store.read_state()
    synced = state.get(str(season), {}).get("synced_team_games") == team_games
    if synced and not force and all(store.exists(t, season) for t in SEASON_TABLES):
        log.info("Already up to date (%d games)", team_games // 2)
        return False

    # Fetch and check everything before writing, so tables never disagree.
    fresh = {"standings": check(standings, "standings", season)}
    for table, (fetcher, _) in SEASON_TABLES.items():
        if table in fresh:
            continue
        try:
            fresh[table] = check(fetcher(season), table, season)
        except FetchError as exc:
            if table not in TRACKING:
                raise
            log.warning("Keeping the previous %s: %s", table, exc)

    known = set(store.read("players")["player_id"]) if store.exists("players") else set()
    if not set(fresh["player_seasons"]["player_id"]) <= known:
        store.write(datasets.players(season), "players")

    day = fresh["player_games"]["game_date"].max().date().isoformat()
    for table, df in fresh.items():
        store.write(df, table, season)
        if table != "player_games":  # already dated, row by row
            store.write_snapshot(df, table, season, day)

    synced = in_sync(fresh)
    if not synced:
        log.warning("NBA.com is still updating; the next refresh will fetch again")
    state[str(season)] = {
        "synced_team_games": team_games if synced else None,
        "data_through": day,
        "refreshed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    store.write_state(state)
    log.info("Updated %s through %s", config.season_label(season), day)
    return True
