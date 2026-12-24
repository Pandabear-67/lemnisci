"""What we pull from NBA.com, and the shape we store it in.

Every table has lower-case columns and an integer `season`. Player stats are
season totals, so rates can be derived exactly; percentages are 0-1 fractions.
"""

from datetime import date

import pandas as pd
from nba_api.stats.endpoints import (
    leaguedashplayerstats,
    leaguedashptdefend,
    leaguedashteamstats,
    leaguegamelog,
    leaguehustlestatsplayer,
    leaguestandingsv3,
    playerindex,
)

from .client import fetch
from .config import season_label

# Advanced/Defense repeat the Base columns; only these are new.
ADVANCED = [
    "off_rating", "def_rating", "net_rating", "ast_pct", "ast_to", "ast_ratio",
    "oreb_pct", "dreb_pct", "reb_pct", "tm_tov_pct", "efg_pct", "ts_pct",
    "usg_pct", "pace", "pie", "poss",
]
DEFENSE = [
    "pct_dreb", "pct_stl", "pct_blk", "opp_pts_off_tov", "opp_pts_2nd_chance",
    "opp_pts_fb", "opp_pts_paint", "def_ws",
]
BASE = [
    "player_id", "player_name", "team_id", "team_abbreviation", "age", "gp", "w",
    "l", "min", "fgm", "fga", "fg_pct", "fg3m", "fg3a", "fg3_pct", "ftm", "fta",
    "ft_pct", "oreb", "dreb", "reb", "ast", "tov", "stl", "blk", "blka", "pf",
    "pfd", "pts", "plus_minus", "dd2", "td3", "team_count",
]
STANDINGS = {
    "TeamID": "team_id", "TeamCity": "team_city", "TeamName": "team_name",
    "Conference": "conference", "PlayoffRank": "conference_rank",
    "WINS": "wins", "LOSSES": "losses", "WinPCT": "win_pct",
    "ConferenceGamesBack": "conference_games_back", "PointsPG": "pts_pg",
    "OppPointsPG": "opp_pts_pg", "DiffPointsPG": "diff_pts_pg",
}
TEAM = [
    "team_id", "team_name", "gp", "w", "l", "w_pct", "min", "off_rating",
    "def_rating", "net_rating", "ast_pct", "ast_to", "ast_ratio", "oreb_pct",
    "dreb_pct", "reb_pct", "tm_tov_pct", "efg_pct", "ts_pct", "pace", "poss", "pie",
]
HUSTLE = [
    "contested_shots", "contested_shots_2pt", "contested_shots_3pt", "deflections",
    "charges_drawn", "screen_assists", "screen_ast_pts", "loose_balls_recovered",
]
# Reported as 0 in 2016-17, before the NBA tracked them.
HUSTLE_FROM_2018 = [
    "off_loose_balls_recovered", "def_loose_balls_recovered", "box_outs",
    "off_boxouts", "def_boxouts", "box_out_player_team_rebs", "box_out_player_rebs",
]
GAME_DROP = ["season_id", "video_available", "fantasy_pts", "team_name"]


def _lower(df: pd.DataFrame) -> pd.DataFrame:
    return df.rename(columns=str.lower)


def _with_season(df: pd.DataFrame, season: int) -> pd.DataFrame:
    df = df.reset_index(drop=True)
    df.insert(0, "season", season)
    return df


def _through(day: date | None) -> str:
    """The API's end-date filter; empty means the whole season."""
    return day.strftime("%m/%d/%Y") if day else ""


def _player_stats(
    season: int, measure: str = "Base", experience: str = "", through: date | None = None
) -> pd.DataFrame:
    return _lower(
        fetch(
            leaguedashplayerstats.LeagueDashPlayerStats,
            season=season_label(season),
            measure_type_detailed_defense=measure,
            per_mode_detailed="Totals",
            player_experience_nullable=experience,
            date_to_nullable=_through(through),
        )
    )


def combine_player_stats(base, advanced, defense, rookies) -> pd.DataFrame:
    """One row per player; traded players are already combined by NBA.com."""
    df = base[BASE]
    for extra, columns in ((advanced, ADVANCED), (defense, DEFENSE)):
        df = df.merge(
            extra[["player_id", *columns]],
            on="player_id", how="left", validate="one_to_one",
        )
    return df.assign(is_rookie=df["player_id"].isin(rookies["player_id"]))


def player_seasons(season: int, through: date | None = None) -> pd.DataFrame:
    df = combine_player_stats(
        _player_stats(season, through=through),
        _player_stats(season, "Advanced", through=through),
        _player_stats(season, "Defense", through=through),
        _player_stats(season, experience="Rookie", through=through),
    )
    return _with_season(df, season)


def player_games(season: int) -> pd.DataFrame:
    df = _lower(
        fetch(
            leaguegamelog.LeagueGameLog,
            season=season_label(season),
            player_or_team_abbreviation="P",
        )
    ).drop(columns=GAME_DROP)
    df["game_date"] = pd.to_datetime(df["game_date"])
    # Not tracked before 1996-97: arrives as all None, which has no usable dtype.
    df["plus_minus"] = df["plus_minus"].astype("float64")
    return _with_season(df, season)


def standings(season: int) -> pd.DataFrame:
    df = fetch(leaguestandingsv3.LeagueStandingsV3, season=season_label(season))
    return _with_season(df[list(STANDINGS)].rename(columns=STANDINGS), season)


def team_seasons(season: int, through: date | None = None) -> pd.DataFrame:
    df = _lower(
        fetch(
            leaguedashteamstats.LeagueDashTeamStats,
            season=season_label(season),
            measure_type_detailed_defense="Advanced",
            per_mode_detailed="Totals",
            date_to_nullable=_through(through),
        )
    )
    return _with_season(df[TEAM], season)


def combine_split_players(df: pd.DataFrame) -> pd.DataFrame:
    """Merge the rows NBA.com splits when a traded player's position changes."""
    df = df.assign(expected=df["normal_fg_pct"] * df["d_fga"])
    out = df.groupby("close_def_person_id", as_index=False).agg(
        player_name=("player_name", "last"),
        gp=("gp", "sum"),
        d_fgm=("d_fgm", "sum"),
        d_fga=("d_fga", "sum"),
        expected=("expected", "sum"),
    )
    shots = out["d_fga"].where(out["d_fga"] > 0)
    out["d_fg_pct"] = out["d_fgm"] / shots
    out["normal_fg_pct"] = out.pop("expected") / shots
    out["pct_plusminus"] = out["d_fg_pct"] - out["normal_fg_pct"]
    return out.rename(columns={"close_def_person_id": "player_id"})


def player_defended_shots(season: int, through: date | None = None) -> pd.DataFrame:
    """How opponents shot against each player versus how they normally shoot."""
    df = _lower(
        fetch(
            leaguedashptdefend.LeagueDashPtDefend,
            season=season_label(season),
            defense_category="Overall",
            per_mode_simple="Totals",
            date_to_nullable=_through(through),
        )
    )
    return _with_season(combine_split_players(df), season)


def player_hustle(season: int, through: date | None = None) -> pd.DataFrame:
    df = _lower(
        fetch(
            leaguehustlestatsplayer.LeagueHustleStatsPlayer,
            season=season_label(season),
            per_mode_time="Totals",
            date_to_nullable=_through(through),
        )
    ).rename(columns={"g": "gp"})
    df = df[["player_id", "player_name", "gp", "min", *HUSTLE, *HUSTLE_FROM_2018]].copy()
    if season < 2018:
        df[HUSTLE_FROM_2018] = float("nan")
    return _with_season(df, season)


def players(season: int) -> pd.DataFrame:
    """Every player in league history: position, size, draft and career span."""
    df = _lower(
        fetch(playerindex.PlayerIndex, season=season_label(season), historical_nullable=1)
    )
    name = df["player_first_name"].fillna("") + " " + df["player_last_name"].fillna("")
    out = df[["person_id", "position", "height", "weight", "country", "draft_year",
              "draft_round", "draft_number"]].rename(columns={"person_id": "player_id"})
    out.insert(1, "player_name", name.str.strip())
    # NBA.com gives the year a season starts; convert to our end-year seasons.
    out["first_season"] = pd.to_numeric(df["from_year"]).astype("Int64") + 1
    out["last_season"] = pd.to_numeric(df["to_year"]).astype("Int64") + 1
    return out
