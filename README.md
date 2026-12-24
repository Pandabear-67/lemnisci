# Lemnisci: NBA awards tracker

Predicts the NBA award races (MVP, DPOY, ROY) and updates them every Sunday.

1. **Data:** live and historical stats from the NBA's stats API
2. **Models:** one per award, trained on every vote since 1997
3. **Website:** in `site/`, shows the top five for each award

The name comes from the ribbons given to victors in ancient Rome.

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Python 3.10+.

```
uv sync                     # add --extra notebooks for Jupyter and the ML libraries
uv run awards backfill      # once: every season since 1990-91, several minutes
uv run awards votes         # once a year: award votes from saved pages
uv run awards build         # after backfill or votes: the table models train on
uv run awards refresh       # any time: update the current season, that table and the predictions
uv run awards predict       # rank the current MVP, DPOY and ROY races
uv run awards replay        # once a year: rebuild the website's track record
uv run awards weekly        # refresh, then publish this week's ranking with movement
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

### Training table

`data/features/player_seasons.parquet` combines the tables above into one cleaned row per player per season since 1997. All three awards use it, each with its own candidates and target:

```python
from awards_tracker import features

mvp = features.training("mvp")               # past candidates, target `mvp_share`
X = mvp[features.feature_columns(mvp)]
pool = features.candidates("mvp")            # also includes the live season
```

- Stats are per game or rates, never totals, so partial and shortened seasons compare fairly.
- `_z` columns are relative to that season's regular players.
- Missing values are real gaps (defended shots before 2014, hustle before 2017) and are left empty.
- Split train and test by season, never at random: players in a season compete for the same votes.

### Models

The final model is a linear model that predicts each candidate's share of the vote. On unseen seasons it tied with the best of XGBoost, LightGBM, CatBoost, a random forest and two neural networks, so the simplest one was kept. A transformer came closest and is worth rechecking against this season's votes.

- `notebooks/01_baselines.ipynb`: the data split and how far one stat gets you
- `notebooks/02_model_comparison.ipynb`: all models compared, and the choice
- `notebooks/03_final_model.ipynb`: what drives the predictions, and the current races

`scripts/compare_models.py` reruns the comparison (needs `--extra modeling`); its results are in `reports/`.

### Weekly ranking

The model is not retrained during the season. It is saved in `models/linear.json`, and each week it ranks players on their season so far.

`scripts/schedule_weekly.ps1` registers a Windows task that runs `awards weekly --push` every Sunday at 9:00, retries every two hours if NBA.com or GitHub is down, and catches up if the PC was off:

```
powershell -ExecutionPolicy Bypass -File scripts/schedule_weekly.ps1
```

Rankings are saved in `data/rankings/<season>/`, one file a week, with each player's rank and share from the week before. The log is `data/logs/weekly.log`.

### Website

`site/` is a plain static site with no build step. Each weekly run rewrites `site/data/rankings.json` and saves any missing player photo in `site/photos/`. With `--push`, it also commits just those files to `master` on GitHub, and Vercel updates the site from there. Other work in the folder is never sent. To rebuild the files by hand, run `awards site`. To view it locally:

```
uv run python -m http.server 8000 --directory site
```

### Once a year, after the awards are announced

1. `awards refresh --force`, for the final stats
2. Save the season's awards page in `data/raw/basketball_reference/mvp_votes/<season>.html`, then `awards votes`
3. `awards build`, then `awards train`
4. `awards replay`, which adds the season to the track record

The track record replays every season since 2006-07 as it stood at Christmas, late January, late February, mid-March and the end, each with a model trained only on earlier seasons. The website shows the point the current season has reached. The model's settings were tuned on seasons up to 2016-17, so results for those are slightly flattering.

### Source tables

```python
from awards_tracker import store

stats = store.read("player_seasons")         # all seasons
live = store.read("player_seasons", 2027)    # one season
```

`data/` is not in git. `backfill` and `refresh` rebuild the NBA tables. `award_votes.csv` is built by `awards votes` from saved award pages in `data/raw/basketball_reference/mvp_votes/`, so keep a backup of those.

## Layout

```
src/awards_tracker/   config, client, datasets, store, ingest, votes, features,
                      models, evaluation, predict, weekly, website, publish, replay, cli
site/                 the website
models/               the saved model and its track record
notebooks/            01-03 build the current model; MVP_Model and model_training are the original
scripts/              the model comparison and the Sunday schedule
reports/              results of the model comparison
tests/
```

## The original MVP model

**Tech used:** Scikit-learn, Pandas, Selenium, BeautifulSoup

Its notebooks are kept for reference. The CSV files they read are not in the repository.

The model is trained on player and team stats starting from the 1990 season. Why 1990? I wanted to consider data that would be from the "Modern Era" of basketball to help capture trends in an evolving game. Player stats like point per game (ppg), assists per game (apg), rebounds per game (RBG) and advanced stats like VORP played a major role in helping to predict the MVP. The model, after updates from the final day of the 2023-2024 season, predicted Nikola Jokic as the MVP which aligns with the official NBA MVP Ladder as well as other highly credible MVP award trackers. 

**Update:** Nikola Jokic is the MVP for 2023-2024 which is the predicted winner by the model.
