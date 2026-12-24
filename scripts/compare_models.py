"""Compare model families. Run `tune` for each award, then `choose`, then `test`.

tune    pick settings per family inside the training seasons, then score validation
choose  pick one family from validation scores alone
test    score every tuned family on the test seasons, once
"""

import argparse
import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from awards_tracker import evaluation as ev
from awards_tracker import features, models

REPORTS = Path(__file__).resolve().parents[1] / "reports"
warnings.filterwarnings("ignore", message=".*disable_cached.*")


def _load(name):
    return json.loads((REPORTS / name).read_text())


def _save(name, data):
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / name).write_text(json.dumps(data, indent=1))


def _tuned(award, family, deep=False):
    """Tuning result; with `deep`, the second round where a family had one."""
    suffix = "_deep" if deep and family in models.DEEP_SEARCH else ""
    return _load(f"tune_{award}_{family}{suffix}.json")


def tune(award, families, deep, device):
    df = features.training(award)
    df = df[~df["season"].isin(ev.TEST)]
    target = f"{award}_points_pct"
    for family in families:
        start = time.time()
        extra = {"device": device} if family in ("mlp", "transformer") else {}
        folds = [(settings, ev.cross_validate(lambda: models.make(family, award, {**settings, **extra}), df, target))
                 for settings in models.sample_settings(family, deep=deep)]
        settings, cv = max(folds, key=lambda f: f[1]["ndcg5"].mean())
        train, val = ev.fit_and_score(
            models.make(family, award, {**settings, **extra}), df, target, ev.TRAIN, ev.VALIDATION)
        _save(f"tune_{award}_{family}{'_deep' if deep else ''}.json", {
            "settings": settings, "cv": cv.to_dict("list"), "val": val.to_dict("list"),
            "train": train.to_dict("list"), "all_cv_ndcg5": [f[1]["ndcg5"].mean() for f in folds]})
        print(f"{award:5}{family:14} ndcg train {train['ndcg5'].mean():.3f} cv {cv['ndcg5'].mean():.3f} "
              f"val {val['ndcg5'].mean():.3f}  {time.time() - start:4.0f}s {settings}", flush=True)


def choose(deep):
    """Simplest family within one standard error of the best validation score, over all awards."""
    scores = pd.DataFrame({
        family: np.concatenate([_tuned(a, family, deep)["val"]["ndcg5"] for a in features.AWARDS])
        for family in models.FAMILIES})
    best = scores.mean().idxmax()
    gap = scores.rsub(scores[best], axis=0)
    table = pd.DataFrame({"ndcg5": scores.mean(), "gap": gap.mean(), "gap_se": gap.std() / len(gap) ** 0.5})
    pick = next(f for f in models.FAMILIES if table.loc[f, "gap"] <= table.loc[f, "gap_se"])
    print(table.round(3).to_string(), f"\nbest: {best}   chosen: {pick}")
    _save("choice_deep.json" if deep else "choice.json", {"best": best, "chosen": pick})


def test(award, deep):
    _load("choice_deep.json" if deep else "choice.json")  # the choice must come first
    df = features.training(award)
    for family in models.DEEP_SEARCH if deep else models.FAMILIES:
        settings = _tuned(award, family, deep)["settings"]
        _, unseen = ev.fit_and_score(
            models.make(family, award, settings), df, f"{award}_points_pct",
            [*ev.TRAIN, *ev.VALIDATION], ev.TEST)
        _save(f"test_{award}_{family}{'_deep' if deep else ''}.json", unseen.to_dict("list"))
        print(f"{award:5}{family:14}", unseen.mean().round(3).to_dict(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=["tune", "choose", "test"])
    parser.add_argument("--award", choices=features.AWARDS)
    parser.add_argument("--families", nargs="+", default=list(models.FAMILIES), choices=list(models.FAMILIES))
    parser.add_argument("--device", default="cpu", help="cuda trains the neural networks on a GPU")
    parser.add_argument("--deep", action="store_true", help="second, larger search for the closest challengers")
    args = parser.parse_args()
    if args.stage == "choose":
        choose(args.deep)
    elif args.stage == "tune":
        tune(args.award, [f for f in args.families if not args.deep or f in models.DEEP_SEARCH], args.deep, args.device)
    else:
        test(args.award, args.deep)
