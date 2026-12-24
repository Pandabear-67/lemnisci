"""Writes what the website needs: site/data/rankings.json and the players' photos."""

import json
import logging
from datetime import date

import pandas as pd
import requests

from . import config, features, predict, replay, store, weekly

log = logging.getLogger(__name__)

TOP = 5
HEADSHOT = "https://cdn.nba.com/headshots/nba/latest/1040x760/{}.png"

# The model's share of the vote, in words. In 60 races replayed with full-season
# stats (2007-2026), players above 50% won 15 of 17 times, 20-50% about half the
# time, 5-20% about 1 in 10, and below 5% (top ten only) about 1 in 80.
LABELS = [(0.5, "Clear favorite"), (0.2, "Strong contender"), (0.05, "Contender"), (0, "Long shot")]


def _number(column, digits=1, scale=1, suffix="", signed=False):
    return lambda p: f"{p[column] * scale:{'+' if signed else ''}.{digits}f}{suffix}"


def _percent(column):
    return _number(column, scale=100, suffix="%")


_SCORING = [("PPG", _number("pts_pg")), ("RPG", _number("reb_pg")),
            ("APG", _number("ast_pg"))]
STATS = {
    "mvp": [*_SCORING, ("True shooting", _percent("ts_pct")),
            ("Net rating", _number("net_rating", signed=True)),
            ("Team wins", _percent("team_w_pct"))],
    "dpoy": [("Blocks per game", _number("blk_pg")), ("Steals per game", _number("stl_pg")),
             ("RPG", _number("reb_pg")), ("Deflections per game", _number("deflections_pg")),
             ("Shots contested per game", _number("contested_shots_pg")),
             ("Defensive rating", _number("def_rating"))],
    "roy": [*_SCORING, ("True shooting", _percent("ts_pct")), ("Minutes per game", _number("mpg")),
            ("Games played", _number("gp", digits=0))],
}

def _defense(p):
    """None when the team defends better overall: that is no reason to rank a player."""
    better = -p["def_rating_vs_team"]
    if better < 0.05:
        return None
    return f"allows {better:.1f} fewer points per 100 possessions than the team overall"


# The model uses up to 90 overlapping stats, so reasons are added up by theme.
# label: (evidence shown, the model's stats without their _z suffix)
REASONS = {
    "Scoring": (lambda p: f"{p['pts_pg']:.1f} points a game",
                "pts_pg fgm_pg fga_pg fg3m_pg fg3a_pg ftm_pg fta_pg"),
    "Offensive workload": (lambda p: f"uses {p['usg_pct']:.0%} of team plays", "usg_pct"),
    "Shooting efficiency": (lambda p: f"{p['ts_pct']:.1%} true shooting",
                            "ts_pct fg_pct fg3_pct ft_pct efg_pct"),
    "Playmaking": (lambda p: f"{p['ast_pg']:.1f} assists a game",
                   "ast_pg ast_pct ast_to tov_pg tm_tov_pct screen_assists_pg"),
    "Rebounding": (lambda p: f"{p['reb_pg']:.1f} rebounds a game",
                   "reb_pg oreb_pg dreb_pg oreb_pct dreb_pct reb_pct pct_dreb box_outs_pg"),
    "Steals and deflections": (
        lambda p: f"{p['stl_pg']:.1f} steals a game",
        "stl_pg pct_stl deflections_pg loose_balls_recovered_pg"),
    "Shot blocking": (lambda p: f"{p['blk_pg']:.1f} blocks a game",
                      "blk_pg pct_blk contested_shots_pg"),
    "Defensive impact": (
        _defense,
        "def_ws_pg def_rating def_rating_vs_team d_fga_pg d_fg_pct_diff pts_saved_pg "
        "charges_drawn_pg"),
    "All-around production": (lambda p: f"{p['pie']:.1%} player impact estimate",
                              "pie dd2_pg td3_pg"),
    "On-court results": (
        lambda p: f"team {p['net_rating']:+.1f} per 100 possessions with them on court",
        "plus_minus_pg net_rating off_rating"),
    "Team success": (
        lambda p: f"team wins {p['team_w_pct']:.0%} of games",
        "team_w_pct team_win_rank conference_rank team_off_rating team_def_rating "
        "team_net_rating team_pace team_def_rank"),
    "Playing time": (lambda p: f"{p['mpg']:.1f} minutes a game, {p['gp']} games",
                     "mpg games_share qualifying_share pf_pg was_traded"),
    "Past award votes": (lambda p: "received votes in earlier seasons",
                         "prev_mvp_share prior_mvp_wins prev_dpoy_share prior_dpoy_wins"),
    "Age, position and draft spot": (lambda p: f"age {p['age']:.0f}",
                                     "age draft_number is_guard is_forward is_center is_rookie"),
}
THEME = {stat: label for label, (_, stats) in REASONS.items() for stat in stats.split()}


def label(share: float, day: date) -> str:
    """Describe a player's position. Big leads are less safe before mid-March."""
    text = next(text for lowest, text in LABELS if share >= lowest)
    early = day.month >= 10 or (day.month, day.day) < (3, 15)
    return "Early favorite" if early and text == "Clear favorite" else text


def by_theme(contributions: pd.DataFrame) -> pd.DataFrame:
    """Add up each player's score contributions by theme."""
    themes = [THEME[c.removesuffix("_z")] for c in contributions.columns]
    return contributions.T.groupby(themes).sum().T


def _movement(row) -> dict:
    if pd.isna(row.previous_rank):
        return {"previous_rank": None}
    return {"previous_rank": int(row.previous_rank)}


def _award(award, ranked, live, model, history) -> dict:
    pool = features.candidates(award, live).set_index("player_id")
    reasons = by_theme(model.contributions(pool))
    # Before the ballot limit: that is for matching votes, not for comparing players.
    shares = pd.Series(model.shares(pool), index=pool.index)
    day = date.fromisoformat(ranked["date"].iloc[0])
    players = []
    for row in ranked.head(TOP).itertuples():
        stats = pool.loc[row.player_id]
        if stats["gp"] != row.gp:
            raise ValueError("The stats are newer than the latest ranking; run `awards weekly --force`")
        helped = reasons.loc[row.player_id].sort_values(ascending=False)
        evidence = {label: REASONS[label][0](stats) for label in helped.index[helped > 0]}
        best = [label for label, detail in evidence.items() if detail][:3]
        players.append({
            "id": row.player_id, "name": row.player_name, "team": row.team_abbreviation,
            "rank": row.rank, "label": label(shares[row.player_id], day), **_movement(row),
            "can_reach_65": bool(row.can_reach_65),
            "stats": [{"label": label, "value": show(stats)} for label, show in STATS[award]],
            "reasons": [{"label": label, "detail": evidence[label], "weight": round(helped[label], 3)}
                        for label in best],
        })
    ids = [p["id"] for p in players]
    weeks = []
    for week in history:
        ranks = week[week["award"] == award].set_index("player_id")["rank"].reindex(ids)
        weeks.append({"date": week["date"].iloc[0],
                      "ranks": [None if pd.isna(r) else int(r) for r in ranks]})
    return {"players": players, "history": weeks}


def save_photos(player_ids) -> None:
    """Download missing headshots. The page shows initials for any that fail."""
    for player_id in player_ids:
        path = config.SITE_PHOTOS / f"{player_id}.png"
        if path.exists():
            continue
        try:
            reply = requests.get(HEADSHOT.format(player_id), timeout=20)
            reply.raise_for_status()
        except requests.RequestException as exc:
            log.warning("No photo for player %s: %s", player_id, exc)
            continue
        store.replace(path, lambda p, image=reply.content: p.write_bytes(image))


def track_record(record: list[dict], live: pd.DataFrame) -> dict:
    """Past results at each point of the season, and the point this season has reached."""
    played = live.groupby("team_id")["team_games"].first().mean() / predict.SEASON_GAMES
    points = [{
        "name": point["name"],
        "awards": {award: {
            "won": sum(s["winner_rank"] == 1 for s in seasons),
            "top3": sum((s["winner_rank"] or 99) <= 3 for s in seasons),
            "seasons": seasons,
        } for award, seasons in point["awards"].items()},
    } for point in record]
    return {"now": replay.current_point(record, played), "points": points}


def export() -> None:
    """Rebuild the file from this season's saved weekly rankings."""
    df = pd.read_parquet(config.FEATURES)
    season = int(df["season"].max())
    history = [pd.read_parquet(path) for path in weekly.rankings(season)]
    if not history:
        raise ValueError("No ranking to show yet; run `awards weekly`")
    latest, live = history[-1], df[df["season"] == season]
    models = predict.load()
    record = json.loads(config.TRACK_RECORD.read_text(encoding="utf-8"))
    data = {
        "season": config.season_label(season),
        "through": latest["date"].iloc[0],
        "published": latest["published"].iloc[0],
        "record": track_record(record, live),
        "awards": {a: _award(a, latest[latest["award"] == a], live, models[a], history)
                   for a in features.AWARDS},
    }
    save_photos({p["id"] for award in data["awards"].values() for p in award["players"]})
    text = json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False)
    store.replace(config.SITE_DATA, lambda p: p.write_text(text, encoding="utf-8"))


def is_current() -> bool:
    """Does the website already show the latest saved ranking?"""
    saved = weekly.rankings(config.current_season())
    if not saved:
        return True
    if not config.SITE_DATA.exists():
        return False
    return json.loads(config.SITE_DATA.read_text(encoding="utf-8"))["through"] == saved[-1].stem
