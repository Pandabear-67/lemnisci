"""Command line entry point: `awards backfill | refresh | votes | build | predict | status`."""

import argparse
import logging
import sys

from . import config, features, ingest, predict, store, votes
from .client import FetchError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="awards", description=__doc__)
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
    sub.add_parser("predict", help="rank the current award races")
    sub.add_parser("status", help="show what is stored")

    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows pipes cannot print 'Dončić' otherwise
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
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
        elif args.command == "predict":
            show(predict.run())
        else:
            status()
    except (FetchError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def show(result) -> None:
    for award, rows in result.groupby("award", sort=False):
        print(f"\n{award.upper()} race, games through {rows['date'].iloc[0]}")
        for row in rows.head(10).itertuples():
            warning = "" if row.can_reach_65 else "  (cannot reach 65 games)"
            print(f"{row.rank:3} {row.player_name:26} {row.team_abbreviation} {row.vote_share:6.1%}{warning}")


def status() -> None:
    for table in ingest.SEASON_TABLES:
        seasons = sorted(int(f.stem) for f in (config.NBA_DIR / table).glob("*.parquet"))
        span = f"{len(seasons)} seasons, {seasons[0]}-{seasons[-1]}" if seasons else "empty"
        print(f"{table:22} {span}")
    for season, info in store.read_state().items():
        print(f"live {season}: through {info['data_through']}, refreshed {info['refreshed_at']}")


if __name__ == "__main__":
    sys.exit(main())
