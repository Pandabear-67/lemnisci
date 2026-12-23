"""Parquet storage: one file per table per season, plus dated snapshots."""

import json
import os
from pathlib import Path

import pandas as pd

from . import config


def _path(table: str, season: int | None = None) -> Path:
    if season is None:
        return config.NBA_DIR / f"{table}.parquet"
    return config.NBA_DIR / table / f"{season}.parquet"


def _replace(path: Path, write) -> None:
    """Write beside the target then swap, so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    write(tmp)
    os.replace(tmp, path)


def write(df: pd.DataFrame, table: str, season: int | None = None) -> None:
    _replace(_path(table, season), lambda p: df.to_parquet(p, index=False))


def exists(table: str, season: int | None = None) -> bool:
    return _path(table, season).exists()


def read(table: str, season: int | None = None) -> pd.DataFrame:
    """Load one season, a season-less table, or every season when omitted."""
    path = _path(table, season)
    if path.exists():
        return pd.read_parquet(path)
    folder = config.NBA_DIR / table
    files = sorted(folder.glob("*.parquet")) if season is None else []
    if not files:
        raise FileNotFoundError(f"No stored data for {table} {season or ''}; run `awards backfill`")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def write_snapshot(df: pd.DataFrame, table: str, season: int, day: str) -> None:
    path = config.SNAPSHOT_DIR / table / str(season) / f"{day}.parquet"
    _replace(path, lambda p: df.to_parquet(p, index=False))


def read_state() -> dict:
    path = config.NBA_DIR / "state.json"
    return json.loads(path.read_text()) if path.exists() else {}


def write_state(state: dict) -> None:
    text = json.dumps(state, indent=2)
    _replace(config.NBA_DIR / "state.json", lambda p: p.write_text(text))
