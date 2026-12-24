"""Paths and season arithmetic.

A season is always the integer year it ends in: 2027 means 2026-27.
"""

import os
from datetime import date
from pathlib import Path

ROOT = Path(os.environ.get("AWARDS_ROOT", Path(__file__).resolve().parents[2]))
DATA = ROOT / "data"
NBA_DIR = DATA / "nba"
SNAPSHOT_DIR = DATA / "snapshots"
AWARD_PAGES = DATA / "raw" / "basketball_reference" / "mvp_votes"
FEATURES = DATA / "features" / "player_seasons.parquet"
MODEL = ROOT / "models" / "linear.json"
TRACK_RECORD = ROOT / "models" / "track_record.json"
SITE_DATA = ROOT / "site" / "data" / "rankings.json"
SITE_PHOTOS = ROOT / "site" / "photos"
RANKINGS = DATA / "rankings"
PREDICTIONS = DATA / "predictions"
AWARD_VOTES = DATA / "reference" / "award_votes.csv"

FIRST_SEASON = 1991  # game logs and standings
FIRST_STATS_SEASON = 1997  # season-level player and team stats
FIRST_DEFENDED_SHOTS_SEASON = 2014
FIRST_HUSTLE_SEASON = 2017  # 2015-16 exists but covers only 147 players


def current_season(today: date | None = None) -> int:
    """The season in progress, or the last one finished during the summer."""
    today = today or date.today()
    return today.year + 1 if today.month >= 10 else today.year


def season_label(season: int) -> str:
    """2027 -> '2026-27', the form NBA.com expects."""
    return f"{season - 1}-{season % 100:02d}"
