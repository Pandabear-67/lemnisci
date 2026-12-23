"""Award voting history, parsed from saved Basketball-Reference pages.

Votes are published once a year and are not on NBA.com. This only reads pages
already on disk; it never downloads any.
"""

import re
import unicodedata
from pathlib import Path

import pandas as pd
from lxml import html

AWARDS = ("mvp", "dpoy", "roy")
FIELDS = {
    "votes_first": "first_place_votes",
    "points_won": "points_won",
    "points_max": "points_max",
    "award_share": "share",
}
SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
# Basketball-Reference name -> NBA.com name, both normalized.
ALIASES = {"steve smith": "steven smith"}


def fix_encoding(text: str) -> str:
    """Undo UTF-8 that was saved as Latin-1 ('JokiÄ\\x87' -> 'Jokić')."""
    try:
        return text.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return text


def normalize(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z ]", "", ascii_name.lower().replace("-", " ")).split()
    return " ".join(w for w in words if w not in SUFFIXES)


def parse_page(page: str, season: int) -> pd.DataFrame:
    # Tables below the first few are shipped inside HTML comments.
    doc = html.fromstring(page.replace("<!--", "").replace("-->", ""))
    records = []
    for award in AWARDS:
        rows = doc.xpath(f'//table[@id="{award}"]/tbody/tr[td[@data-stat="player"]]')
        if not rows:
            raise ValueError(f"No {award} table in the {season} awards page")
        for row in rows:
            cell = {c.get("data-stat"): c.text_content().strip() for c in row}
            records.append(
                {
                    "season": season,
                    "award": award,
                    "rank": cell["rank"],
                    "player_name": fix_encoding(cell["player"]),
                    **{new: cell[old] for old, new in FIELDS.items()},
                }
            )
    df = pd.DataFrame(records)
    # Ties are ranked '3T'.
    df["rank"] = df["rank"].str.rstrip("T").astype(int)
    df[list(FIELDS.values())] = df[list(FIELDS.values())].apply(pd.to_numeric)
    return df


def add_player_ids(votes: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """Attach NBA.com ids by name, among players active that season."""
    index = players.assign(key=players["player_name"].map(normalize))
    votes = votes.assign(key=votes["player_name"].map(normalize).replace(ALIASES))
    votes["row"] = range(len(votes))
    hits = votes.merge(index[["key", "player_id", "first_season", "last_season"]], on="key")
    hits = hits[hits["season"].between(hits["first_season"], hits["last_season"])]

    counts = votes["row"].map(hits["row"].value_counts()).fillna(0)
    if (counts != 1).any():
        bad = votes.loc[counts != 1, ["season", "award", "player_name"]]
        raise ValueError(f"No unique NBA.com match for:\n{bad.to_string(index=False)}")

    votes["player_id"] = votes["row"].map(hits.set_index("row")["player_id"])
    columns = ["season", "award", "rank", "player_id", "player_name", *FIELDS.values()]
    return votes[columns]


def build(pages: Path, players: pd.DataFrame) -> pd.DataFrame:
    files = sorted(pages.glob("*.html"))
    if not files:
        raise FileNotFoundError(f"No saved award pages in {pages}")
    parsed = [parse_page(f.read_text(encoding="utf-8"), int(f.stem)) for f in files]
    return add_player_ids(pd.concat(parsed, ignore_index=True), players)
