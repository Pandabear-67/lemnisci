from datetime import date

import pandas as pd
import pytest
import requests

from awards_tracker import config, features, predict, website
from awards_tracker.models import CORE


def test_every_model_stat_has_a_theme():
    used = {c for model in predict.load().values() for c in model.columns}
    used |= {c for columns in CORE.values() for c in columns}
    assert {c.removesuffix("_z") for c in used} <= set(website.THEME)


def test_themes_keep_the_total():
    parts = pd.DataFrame({"blk_pg": [1.0], "blk_pg_z": [2.0], "stl_pg_z": [0.5], "age": [-1.0]})
    themes = website.by_theme(parts)
    assert themes["Shot blocking"][0] == 3
    assert themes.sum(axis=1)[0] == pytest.approx(parts.sum(axis=1)[0])


def test_every_award_has_stats_and_a_record():
    assert set(website.STATS) == set(website.CHRISTMAS) == set(features.AWARDS)


def test_a_failed_photo_does_not_stop_the_update(monkeypatch, tmp_path):
    def get(url, timeout):
        reply = requests.Response()
        reply.status_code, reply._content = (404, b"") if "/2.png" in url else (200, b"png")
        return reply

    monkeypatch.setattr(config, "SITE_PHOTOS", tmp_path)
    monkeypatch.setattr(requests, "get", get)
    website.save_photos([1, 2, 3])
    assert sorted(p.name for p in tmp_path.iterdir()) == ["1.png", "3.png"]


@pytest.mark.parametrize("share, day, expected", [
    (0.94, date(2026, 12, 22), "Early favorite"),
    (0.94, date(2027, 3, 14), "Early favorite"),
    (0.94, date(2027, 3, 15), "Clear favorite"),
    (0.38, date(2026, 12, 22), "Strong contender"),
    (0.05, date(2027, 4, 1), "Contender"),
    (0.0, date(2027, 4, 1), "Long shot"),
])
def test_labels(share, day, expected):
    assert website.label(share, day) == expected
