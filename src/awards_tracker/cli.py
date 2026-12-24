"""Command line entry point: `awards backfill | refresh | votes | build | train | predict | weekly | site | status`."""

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from . import config, features, ingest, predict, publish, replay, store, votes, website, weekly
from .client import FetchError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="awards", description=__doc__)
    parser.add_argument("--log", type=Path, help="write output to this file instead of the screen")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("backfill", help="download finished seasons (skips stored ones)")
    p.add_argument("--from", dest="first", type=int, default=config.FIRST_SEASON)
    p.add_argument("--to", dest="last", type=int, default=config.current_season() - 1)
    p.add_argument("--force", action="store_true", help="re-download stored seasons")

    p = sub.add_parser("refresh", help="update the live season")
    p.add_argument("--season", type=int, default=config.current_season())
    p.add_argument("--force", action="store_true", help="fetch even if no new games")

    sub.add_parser("votes", help="rebuild award_votes.csv from saved award pages")
    sub.add_parser("build", help="rebuild the feature table models use")
    sub.add_parser("train", help="once a year: refit and save the model")
    sub.add_parser("replay", help="once a year: rebuild the track record from past seasons")
    sub.add_parser("predict", help="rank the current award races")
    p = sub.add_parser("weekly", help="refresh, then publish this week's ranking")
    p.add_argument("--force", action="store_true", help="publish again even if this week is done")
    p.add_argument("--push", action="store_true", help="also send the website's files to GitHub")
    sub.add_parser("site", help="rebuild the website's data file")
    sub.add_parser("status", help="show what is stored")

    args = parser.parse_args(argv)
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = args.log.open("a", encoding="utf-8", buffering=1)
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows pipes cannot print 'Dončić' otherwise
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    try:
        if args.command == "backfill":
            count = ingest.backfill(args.first, args.last, args.force)
            print(f"Downloaded {count} season tables")
        elif args.command == "refresh":
            if ingest.refresh(args.season, args.force):
                features.build()
                predict.run()
        elif args.command == "votes":
            df = votes.build(config.AWARD_PAGES, store.read("players"))
            config.AWARD_VOTES.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(config.AWARD_VOTES, index=False, encoding="utf-8")
            print(f"Wrote {len(df)} rows to {config.AWARD_VOTES}")
        elif args.command == "build":
            df = features.build()
            print(f"Wrote {len(df)} rows, {len(features.feature_columns(df))} features")
        elif args.command == "train":
            print(f"Saved the model, trained on votes through {predict.train()}")
        elif args.command == "replay":
            replay.download()
            replay.save()
        elif args.command == "weekly":
            result = weekly.run(force=args.force)
            if result is not None:
                show(result)
            if result is not None or not website.is_current():
                website.export()
            if args.push and config.SITE_DATA.exists():
                publish.push_site(f"Weekly rankings, {date.today():%B} {date.today().day}")
        elif args.command == "site":
            website.export()
        elif args.command == "predict":
            show(predict.run())
        else:
            status()
    except (FetchError, publish.PublishError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def movement(row) -> str:
    """'+2' for two places up, 'new' if not ranked last week, blank without a last week."""
    if not hasattr(row, "previous_rank") or row.no_history:
        return ""
    if pd.isna(row.previous_rank):
        return "new"
    change = int(row.previous_rank) - row.rank
    return f"{change:+d}" if change else "="


def show(result) -> None:
    if "previous_rank" in result:
        result = result.assign(no_history=result["previous_rank"].isna().all())
    for award, rows in result.groupby("award", sort=False):
        print(f"\n{award.upper()} race, games through {rows['date'].iloc[0]}")
        for row in rows.head(10).itertuples():
            warning = "" if row.can_reach_65 else "  (cannot reach 65 games)"
            print(f"{row.rank:3} {movement(row):4} {row.player_name:26} {row.team_abbreviation} {row.vote_share:6.1%}{warning}")


def status() -> None:
    for table in ingest.SEASON_TABLES:
        seasons = sorted(int(f.stem) for f in (config.NBA_DIR / table).glob("*.parquet"))
        span = f"{len(seasons)} seasons, {seasons[0]}-{seasons[-1]}" if seasons else "empty"
        print(f"{table:22} {span}")
    for season, info in store.read_state().items():
        print(f"live {season}: through {info['data_through']}, refreshed {info['refreshed_at']}")


if __name__ == "__main__":
    sys.exit(main())
