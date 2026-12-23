# NBA Awards Tracker

Tracks the NBA award races (MVP, DPOY, ROY). It started as a decision-tree MVP predictor and is being rebuilt in phases:

1. **Data ingestion** (done): live and historical stats from the NBA's stats API
2. **Models** (next): one per award, trained on the new data
3. **Live tracker**

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Python 3.10+.

```
uv sync                     # add --extra notebooks for Jupyter and the ML libraries
uv run awards backfill      # once: every season since 1990-91, several minutes
uv run awards refresh       # any time: update the current season
uv run awards status        # what is stored
uv run pytest
```

`backfill` skips what is already stored, so it can be stopped and restarted. `refresh` makes one request when no new games have finished and about ten when they have. After the season ends, run `refresh --force` once to capture the final numbers.

stats.nba.com ignores most cloud servers, so run `refresh` from a home connection.

## Data

A season is the year it ends in: `2027` is 2026-27. Tables join on `season`, `player_id` and `team_id` (NBA.com ids).

| Table | One row per | Seasons |
|---|---|---|
| `data/nba/player_seasons/` | player: season totals, advanced and defensive stats, `is_rookie` | 1997+ |
| `data/nba/player_defended_shots/` | player: opponents' shooting against them vs. normal | 2014+ |
| `data/nba/player_hustle/` | player: deflections, contested shots, charges, box-outs (box-outs from 2018) | 2017+ |
| `data/nba/team_seasons/` | team: ratings, pace, shooting efficiency | 1997+ |
| `data/nba/player_games/` | player per game | 1991+ |
| `data/nba/standings/` | team | 1991+ |
| `data/nba/players.parquet` | player: position, size, draft, career span | all |
| `data/reference/award_votes.csv` | player per award: MVP, DPOY, ROY votes | 1991-2026 |
| `data/snapshots/` | dated copies of the live tables, for race-over-time charts | live season |

```python
from awards_tracker import store

stats = store.read("player_seasons")         # all seasons
live = store.read("player_seasons", 2027)    # one season
```

`data/` is not in git. `backfill` and `refresh` rebuild the NBA tables. `award_votes.csv` is built by `awards votes` from saved award pages in `data/raw/basketball_reference/mvp_votes/`, so keep a backup of those.

## Layout

```
src/awards_tracker/   config, client, datasets, store, ingest, votes, cli
tests/
notebooks/            the original MVP models; archive/ holds old preprocessing
data/legacy/          Basketball-Reference CSVs those notebooks use
scripts/legacy_bbref_scrapers/   retired Selenium scrapers
```

## The original MVP model

**Tech used:** Scikit-learn, Pandas, Selenium, BeautifulSoup

The model is trained on player and team stats starting from the 1990 season. Why 1990? I wanted to consider data that would be from the "Modern Era" of basketball to help capture trends in an evolving game. Player stats like point per game (ppg), assists per game (apg), rebounds per game (RBG) and advanced stats like VORP played a major role in helping to predict the MVP. The model, after updates from the final day of the 2023-2024 season, predicted Nikola Jokic as the MVP which aligns with the official NBA MVP Ladder as well as other highly credible MVP award trackers. 

**Update:** Nikola Jokic is the MVP for 2023-2024 which is the predicted winner by the model.
