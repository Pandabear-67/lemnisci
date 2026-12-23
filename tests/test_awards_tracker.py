from datetime import date

import pandas as pd
import pytest

from awards_tracker import client, config, datasets, ingest, store, votes


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "NBA_DIR", tmp_path / "nba")
    monkeypatch.setattr(config, "SNAPSHOT_DIR", tmp_path / "snapshots")
    return tmp_path


@pytest.mark.parametrize(
    "day, season",
    [(date(2026, 12, 23), 2027), (date(2027, 4, 1), 2027), (date(2027, 8, 1), 2027),
     (date(2027, 10, 1), 2028)],
)
def test_current_season(day, season):
    assert config.current_season(day) == season


def test_season_label_across_century():
    assert [config.season_label(s) for s in (1991, 2000, 2027)] == ["1990-91", "1999-00", "2026-27"]


def test_fetch_retries_then_reports(monkeypatch):
    calls = []

    class Broken:
        def __init__(self, **_):
            calls.append(1)
            raise ValueError("not json")

    monkeypatch.setattr(client.time, "sleep", lambda _: None)
    with pytest.raises(client.FetchError, match="Broken"):
        client.fetch(Broken)
    assert len(calls) == 3


# --- refresh ---------------------------------------------------------------

STANDINGS = pd.DataFrame({"team_id": [1, 2], "wins": [1, 0], "losses": [0, 1]})
GAMES = pd.DataFrame(
    {"player_id": [10, 20], "game_id": ["a", "a"], "game_date": pd.to_datetime(["2026-12-22"] * 2)}
)
STATS = pd.DataFrame({"player_id": [10, 20], "gp": [1, 1]})


@pytest.fixture
def nba(monkeypatch, data_dir):
    """Fake NBA.com whose tables can be changed; records which were requested."""
    tables = {"standings": STANDINGS, "player_games": GAMES, "player_seasons": STATS,
              "team_seasons": pd.DataFrame({"team_id": [1, 2], "gp": [1, 1]}),
              "player_defended_shots": STATS, "player_hustle": STATS,
              "players": STATS[["player_id"]]}
    calls = []
    for name in tables:
        def fake(season, name=name):
            calls.append(name)
            return tables[name]
        monkeypatch.setattr(datasets, name, fake)
        if name in ingest.SEASON_TABLES:
            first = ingest.SEASON_TABLES[name][1]
            monkeypatch.setitem(ingest.SEASON_TABLES, name, (fake, first))
    tables["calls"] = calls
    return tables


def test_refresh_only_checks_standings_when_nothing_new(nba):
    assert ingest.refresh(2027)
    nba["calls"].clear()
    assert not ingest.refresh(2027)
    assert nba["calls"] == ["standings"]


def test_refresh_fetches_again_while_nba_tables_lag(nba):
    nba["player_seasons"] = STATS.assign(gp=[1, 0])
    assert ingest.refresh(2027)
    nba["player_seasons"] = STATS
    assert ingest.refresh(2027)
    assert not ingest.refresh(2027)


def test_bad_response_leaves_stored_data_alone(nba):
    ingest.refresh(2027)
    nba["player_seasons"] = STATS.iloc[:0]
    with pytest.raises(client.FetchError):
        ingest.refresh(2027, force=True)
    assert len(store.read("player_seasons", 2027)) == 2


def test_missing_tracking_data_does_not_block_core_stats(nba):
    nba["player_hustle"] = STATS.iloc[:0]
    assert ingest.refresh(2027)
    assert store.exists("player_seasons", 2027) and not store.exists("player_hustle", 2027)
    nba["player_hustle"] = STATS
    assert ingest.refresh(2027)  # tries again although no new games were played
    assert store.exists("player_hustle", 2027)
    assert not ingest.refresh(2027)


def test_refresh_before_opening_night(nba):
    nba["standings"] = STANDINGS.assign(wins=0, losses=0)
    assert not ingest.refresh(2028)
    assert not store.exists("standings", 2028)


# --- tables ----------------------------------------------------------------

def test_split_players_are_combined_weighted_by_shots():
    raw = pd.DataFrame(
        {"close_def_person_id": [7, 7, 8], "player_name": ["A", "A", "B"], "gp": [2, 1, 1],
         "d_fgm": [30, 5, 0], "d_fga": [60, 20, 0], "normal_fg_pct": [0.4, 0.6, 0.0]}
    )
    a, b = datasets.combine_split_players(raw).to_dict("records")
    assert (a["player_id"], a["gp"], a["d_fga"]) == (7, 3, 80)
    assert a["d_fg_pct"] == pytest.approx(35 / 80)
    assert a["normal_fg_pct"] == pytest.approx(0.45)
    assert pd.isna(b["d_fg_pct"])


def test_untracked_hustle_stats_are_missing_not_zero(monkeypatch):
    columns = ["g", "min", *datasets.HUSTLE, *datasets.HUSTLE_FROM_2018]
    raw = pd.DataFrame([{"PLAYER_ID": 1, "PLAYER_NAME": "A", **{c.upper(): 0 for c in columns}}])
    monkeypatch.setattr(datasets, "fetch", lambda *a, **k: raw)
    assert datasets.player_hustle(2017)["box_outs"].isna().all()
    assert (datasets.player_hustle(2018)["box_outs"] == 0).all()


# --- votes -----------------------------------------------------------------

def _table(award, player, rank="1"):
    cells = {"player": player, "votes_first": "5", "points_won": "50", "points_max": "100",
             "award_share": "0.5"}
    tds = "".join(f'<td data-stat="{k}">{v}</td>' for k, v in cells.items())
    return (f'<table id="{award}"><tbody><tr><th data-stat="rank">{rank}</th>{tds}</tr>'
            "</tbody></table>")


def test_parse_page_reads_commented_tables_ties_and_mojibake():
    garbled = "Nikola Jokić".encode().decode("latin-1")
    page = (f"<html><body>{_table('mvp', garbled)}<!--{_table('dpoy', 'Rudy Gobert', '3T')}-->"
            f"{_table('roy', 'Luka Dončić')}</body></html>")
    df = votes.parse_page(page, 2021)
    assert df["player_name"].tolist() == ["Nikola Jokić", "Rudy Gobert", "Luka Dončić"]
    assert df["award"].tolist() == ["mvp", "dpoy", "roy"]
    assert df["rank"].tolist() == [1, 3, 1]


def test_player_ids_use_career_span_and_reject_unknown_names():
    players = pd.DataFrame(
        {"player_id": [1, 2], "player_name": ["Tim Hardaway", "Tim Hardaway Jr."],
         "first_season": [1990, 2014], "last_season": [2003, 2026]}
    )
    row = {"season": 1997, "award": "mvp", "rank": 4, "player_name": "Tim Hardaway",
           "first_place_votes": 0, "points_won": 1, "points_max": 100, "share": 0.01}
    assert votes.add_player_ids(pd.DataFrame([row]), players)["player_id"].tolist() == [1]
    with pytest.raises(ValueError, match="Nobody"):
        votes.add_player_ids(pd.DataFrame([{**row, "player_name": "Nobody"}]), players)
