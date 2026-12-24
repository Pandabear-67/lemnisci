"""The table models train on: one cleaned row per player per season.

Built from the source tables and never edited by hand, so it can be rebuilt at
any time. The live season has the same columns with empty targets, which lets a
trained model score it directly.

Everything is a rate or a share of games played, never a season total, so a
December row, a 50-game lockout season and a full season are comparable.
"""

import pandas as pd

from . import config, store

AWARDS = ("mvp", "dpoy", "roy")
IDS = ["season", "player_id", "player_name", "team_id", "team_abbreviation"]
# Running totals that grow through the season: useful to show, never to train on.
COUNTS = ["gp", "team_games", "qualifying_games"]
TARGETS = [f"{a}_{t}" for a in AWARDS for t in ("share", "points_pct", "rank")]

PER_GAME = [
    "pts", "reb", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf", "fgm", "fga",
    "fg3m", "fg3a", "ftm", "fta", "plus_minus", "dd2", "td3", "def_ws",
]
RATES = [
    "fg_pct", "fg3_pct", "ft_pct", "ts_pct", "efg_pct", "usg_pct", "ast_pct",
    "ast_to", "oreb_pct", "dreb_pct", "reb_pct", "tm_tov_pct", "off_rating",
    "def_rating", "net_rating", "pie", "pct_stl", "pct_blk", "pct_dreb",
]
ATTEMPTS = {"fg_pct": "fga", "fg3_pct": "fg3a", "ft_pct": "fta"}
TEAM = ["w_pct", "off_rating", "def_rating", "net_rating", "pace"]
HUSTLE = [
    "contested_shots", "deflections", "charges_drawn", "screen_assists",
    "loose_balls_recovered", "box_outs",
]
# Also expressed relative to the league that season (suffix _z), because
# scoring, pace and three-point volume have changed a lot since 1997.
RELATIVE = [
    "mpg", "pts_pg", "reb_pg", "ast_pg", "stl_pg", "blk_pg", "tov_pg", "fg3m_pg",
    "plus_minus_pg", "def_ws_pg", "ts_pct", "usg_pct", "off_rating", "def_rating",
    "net_rating", "pie", "def_rating_vs_team", "pts_saved_pg", "deflections_pg",
    "contested_shots_pg",
]

# (share of team games, minutes per game). Loose enough to keep every player who
# has received a vote since 1997; they only remove players with no chance.
CANDIDATE_MINIMUMS = {"mvp": (0.45, 25), "dpoy": (0.45, 17), "roy": (0.25, 8)}
REGULARS = (0.45, 15)  # the comparison group for _z columns


def _meets(df: pd.DataFrame, minimums: tuple[float, float]) -> pd.Series:
    return (df["games_share"] >= minimums[0]) & (df["mpg"] >= minimums[1])


def _box_score(stats: pd.DataFrame) -> pd.DataFrame:
    out = stats[[*IDS, "age", "gp", *RATES]].copy()
    out["mpg"] = stats["min"] / stats["gp"]
    for column in PER_GAME:
        out[f"{column}_pg"] = stats[column] / stats["gp"]
    # NBA.com reports 0% for players who never attempted a shot.
    for rate, attempts in ATTEMPTS.items():
        out[rate] = out[rate].where(stats[attempts] > 0)
    out["was_traded"] = stats["team_count"] > 1
    return out


def _team_context(standings: pd.DataFrame, teams: pd.DataFrame) -> pd.DataFrame:
    out = teams[["season", "team_id", *TEAM]].rename(columns={c: f"team_{c}" for c in TEAM})
    by_season = out.groupby("season")
    out["team_win_rank"] = by_season["team_w_pct"].rank(ascending=False, method="min")
    out["team_def_rank"] = by_season["team_def_rating"].rank(method="min")
    games = standings.assign(team_games=standings["wins"] + standings["losses"])
    return out.merge(
        games[["season", "team_id", "team_games", "conference_rank"]],
        on=["season", "team_id"], validate="one_to_one",
    )


def _from_games(games: pd.DataFrame) -> pd.DataFrame:
    """Rookie status and games that count toward the 65-game rule.

    A rookie is a player in their first season with a game played. NBA.com's own
    flag is wrong for some players, and its career start is the draft year even
    for players who sat it out injured.

    The 65-game count is close but not official: logs round minutes and leave
    out the NBA Cup final, and the league can grant exceptions.
    """
    minutes = games["min"]
    out = (
        games.assign(full=minutes >= 20, near=minutes.between(15, 20, inclusive="left"))
        .groupby(["season", "player_id"], as_index=False)[["full", "near"]].sum()
    )
    out["qualifying_games"] = out["full"] + out["near"].clip(upper=2)
    out["is_rookie"] = out["season"] == out.groupby("player_id")["season"].transform("min")
    return out.drop(columns=["full", "near"])


def _tracking(defended: pd.DataFrame, hustle: pd.DataFrame) -> pd.DataFrame:
    keys = ["season", "player_id"]
    shots = defended[keys].copy()
    shots["d_fga_pg"] = defended["d_fga"] / defended["gp"]
    shots["d_fg_pct_diff"] = defended["pct_plusminus"]
    # Two points per field goal prevented; positive is good defense.
    shots["pts_saved_pg"] = -2 * defended["pct_plusminus"] * shots["d_fga_pg"]
    effort = hustle[keys].copy()
    for column in HUSTLE:
        effort[f"{column}_pg"] = hustle[column] / hustle["gp"]
    return shots.merge(effort, on=keys, how="outer", validate="one_to_one")


def _targets(votes: pd.DataFrame) -> pd.DataFrame:
    """share: points won / maximum possible. points_pct: share of all points cast.

    DPOY and ROY voters named one player until 2002 and three since, which
    changes the scale of `share`; `points_pct` sums to 1 in every season.
    """
    votes = votes.copy()
    total = votes.groupby(["season", "award"])["points_won"].transform("sum")
    votes["points_pct"] = votes["points_won"] / total
    wide = votes.pivot(
        index=["season", "player_id"], columns="award", values=["share", "points_pct", "rank"]
    )
    wide.columns = [f"{award}_{target}" for target, award in wide.columns]
    return wide.reset_index()


def _add_history(df: pd.DataFrame, votes: pd.DataFrame) -> pd.DataFrame:
    """Past voting only. Win counts start in 1991, where the vote data does."""
    for award in ("mvp", "dpoy"):
        past = votes[votes["award"] == award]
        previous = past.assign(season=past["season"] + 1).set_index(["season", "player_id"])
        keys = pd.MultiIndex.from_frame(df[["season", "player_id"]])
        df[f"prev_{award}_share"] = previous["share"].reindex(keys).fillna(0.0).to_numpy()

        wins = past.loc[past["rank"] == 1, ["season", "player_id"]]
        pairs = df[["season", "player_id"]].merge(wins, on="player_id", suffixes=("", "_won"))
        earlier = pairs[pairs["season_won"] < pairs["season"]]
        counts = earlier.groupby(["season", "player_id"]).size()
        df[f"prior_{award}_wins"] = counts.reindex(keys, fill_value=0).to_numpy()
    return df


def _add_relative(df: pd.DataFrame) -> pd.DataFrame:
    regulars = df[_meets(df, REGULARS)].groupby("season")[RELATIVE]
    mean, std = regulars.mean(), regulars.std()
    scores = {
        f"{c}_z": (df[c] - df["season"].map(mean[c])) / df["season"].map(std[c]) for c in RELATIVE
    }
    return df.assign(**scores)


def assemble(tables: dict[str, pd.DataFrame], votes: pd.DataFrame) -> pd.DataFrame:
    keys = ["season", "player_id"]
    df = _box_score(tables["player_seasons"])
    df = df.merge(
        _team_context(tables["standings"], tables["team_seasons"]),
        on=["season", "team_id"], how="left", validate="many_to_one",
    )
    for part in (
        _from_games(tables["player_games"]),
        _tracking(tables["player_defended_shots"], tables["player_hustle"]),
        _targets(votes),
    ):
        df = df.merge(part, on=keys, how="left", validate="one_to_one")

    players = tables["players"].set_index("player_id")
    position = df["player_id"].map(players["position"]).fillna("")
    for letter, name in (("G", "guard"), ("F", "forward"), ("C", "center")):
        df[f"is_{name}"] = position.str.contains(letter)
    df["draft_number"] = df["player_id"].map(players["draft_number"])

    # Traded players can pass 1: their teams' schedules overlap.
    df["games_share"] = (df["gp"] / df["team_games"]).clip(upper=1)
    df["qualifying_share"] = (df["qualifying_games"] / df["team_games"]).clip(upper=1)
    df["def_rating_vs_team"] = df["def_rating"] - df["team_def_rating"]

    # No votes means 0 in a season that was voted on, unknown in one that was not.
    for award in AWARDS:
        voted = df["season"].isin(votes.loc[votes["award"] == award, "season"])
        for target in ("share", "points_pct"):
            column = f"{award}_{target}"
            df[column] = df[column].fillna(0.0).where(voted)

    df = _add_relative(_add_history(df, votes))
    return df.sort_values(keys, ignore_index=True)


def build() -> pd.DataFrame:
    """Rebuild and save the feature table."""
    names = ("player_seasons", "player_games", "standings", "team_seasons",
             "player_defended_shots", "player_hustle", "players")
    df = assemble({n: store.read(n) for n in names}, pd.read_csv(config.AWARD_VOTES))
    store.replace(config.FEATURES, lambda p: df.to_parquet(p, index=False))
    return df


def feature_columns(df: pd.DataFrame) -> list[str]:
    """Columns a model may use: no identifiers, season totals or voting results."""
    return [c for c in df.columns if c not in {*IDS, *COUNTS, *TARGETS}]


def candidates(award: str, df: pd.DataFrame | None = None) -> pd.DataFrame:
    """Players with a realistic chance at an award; rookies only for ROY."""
    df = pd.read_parquet(config.FEATURES) if df is None else df
    keep = _meets(df, CANDIDATE_MINIMUMS[award])
    if award == "roy":
        keep &= df["is_rookie"]
    return df[keep].reset_index(drop=True)


def training(award: str, df: pd.DataFrame | None = None) -> pd.DataFrame:
    """Candidates from seasons whose votes are known."""
    pool = candidates(award, df)
    return pool[pool[f"{award}_share"].notna()].reset_index(drop=True)
