"""Candidate models behind one interface: fit(df, votes) and predict(df).

`votes` is each player's share of the points cast, summing to 1 per season.
Models with the "softmax" loss learn that split directly: they score every
candidate, turn a season's scores into shares, and compare those with the votes.
Libraries are imported on use, so running one model does not need them all.
"""

import numpy as np
import pandas as pd

from .features import feature_columns

_SHARED = [
    "mpg_z", "games_share", "team_w_pct", "team_win_rank", "pie_z", "net_rating_z",
    "plus_minus_pg_z", "reb_pg_z", "stl_pg_z", "blk_pg_z",
]
# Short, hand-picked lists; the alternative ("all") is every feature.
CORE = {
    "mvp": [*_SHARED, "pts_pg_z", "ast_pg_z", "ts_pct_z", "usg_pct_z", "def_ws_pg_z",
            "prev_mvp_share", "prior_mvp_wins"],
    "dpoy": [*_SHARED, "def_ws_pg_z", "def_rating_z", "def_rating_vs_team_z", "team_def_rank",
             "pts_saved_pg_z", "deflections_pg_z", "contested_shots_pg_z", "is_center",
             "is_guard", "prev_dpoy_share", "prior_dpoy_wins"],
    "roy": [*_SHARED, "pts_pg_z", "ast_pg_z", "ts_pct_z", "usg_pct_z", "tov_pg_z",
            "draft_number", "age"],
}
UNDRAFTED = 61


def _season_codes(df: pd.DataFrame) -> np.ndarray:
    return pd.factorize(df["season"])[0]


def softmax_by_group(scores: np.ndarray, group: np.ndarray) -> np.ndarray:
    """Turn scores into shares that sum to 1 within each group."""
    top = np.full(group.max() + 1, -np.inf)
    np.maximum.at(top, group, scores)
    exp = np.exp(scores - top[group])
    return exp / np.bincount(group, exp)[group]


def _softmax_gradients(scores, votes, group):
    # Scaled up because each player's share of a season is tiny.
    p = softmax_by_group(scores, group)
    return 100 * (p - votes), 100 * np.maximum(p * (1 - p), 1e-6)


class Model:
    def __init__(self, award: str, features: str = "core", **params):
        self.award, self.features, self.params = award, features, params

    def inputs(self, df: pd.DataFrame) -> pd.DataFrame:
        columns = CORE[self.award] if self.features == "core" else feature_columns(df)
        return df[columns].astype("float64")


class Baseline(Model):
    """Rank by the one stat that worked best in the training seasons."""

    def fit(self, df, votes):
        return self

    def predict(self, df):
        return df[self.params["stat"]].fillna(-99).to_numpy()


class Scaled(Model):
    """For models that need complete, similarly sized inputs. Gaps become average."""

    def scale(self, df, fit=False):
        x = self.inputs(df)
        if fit:
            self.columns = list(x.columns)
        x = x[self.columns]  # same stats in the same order as in training, or an error
        if "draft_number" in x:
            x["draft_number"] = x["draft_number"].fillna(UNDRAFTED)
        if fit:
            self.mean, self.std = x.mean().fillna(0), x.std().replace(0, 1).fillna(1)
        return ((x - self.mean) / self.std).clip(-6, 6).fillna(0).to_numpy()


class Linear(Scaled):
    """A weighted sum of stats, turned into vote shares per season."""

    def fit(self, df, votes):
        from scipy.optimize import minimize

        x, y, group = self.scale(df, fit=True), votes.to_numpy(), _season_codes(df)
        seasons, l2 = group.max() + 1, self.params["l2"]

        def loss(w):
            p = softmax_by_group(x @ w, group)
            value = -(y * np.log(p + 1e-12)).sum() / seasons + l2 * (w @ w) / 2
            return value, x.T @ (p - y) / seasons + l2 * w

        self.weights = minimize(loss, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B").x
        return self

    def predict(self, df):
        return self.scale(df) @ self.weights

    def to_dict(self) -> dict:
        return {"award": self.award, "features": self.features, "params": self.params,
                "columns": self.columns, "mean": self.mean.tolist(), "std": self.std.tolist(),
                "weights": self.weights.tolist()}

    @classmethod
    def from_dict(cls, saved: dict) -> "Linear":
        model = cls(saved["award"], saved["features"], **saved["params"])
        model.columns = saved["columns"]
        model.mean = pd.Series(saved["mean"], index=model.columns)
        model.std = pd.Series(saved["std"], index=model.columns)
        model.weights = np.array(saved["weights"])
        return model

    def shares(self, df):
        """Predicted share of the vote; sums to 1 within each season."""
        return softmax_by_group(self.predict(df), _season_codes(df))

    def contributions(self, df):
        """How much each stat adds to each player's score, against an average candidate."""
        return pd.DataFrame(
            self.scale(df) * self.weights, index=df.index, columns=self.inputs(df).columns)


class RandomForest(Model):
    def fit(self, df, votes):
        from sklearn.ensemble import RandomForestRegressor

        self.model = RandomForestRegressor(random_state=0, n_jobs=2, **self.params)
        self.model.fit(self.inputs(df), votes)
        return self

    def predict(self, df):
        return self.model.predict(self.inputs(df))


class XGBoost(Model):
    def fit(self, df, votes):
        import xgboost as xgb

        params = {"nthread": 2, "seed": 0, "base_score": 0.0, **self.params}
        rounds, loss = params.pop("rounds"), params.pop("loss")
        y, group = votes.to_numpy(), _season_codes(df)
        objective = None
        if loss == "softmax":
            objective = lambda scores, _: _softmax_gradients(scores, y, group)  # noqa: E731
        self.model = xgb.train(params, xgb.DMatrix(self.inputs(df), y), rounds, obj=objective)
        return self

    def predict(self, df):
        import xgboost as xgb

        return self.model.predict(xgb.DMatrix(self.inputs(df)))


class LightGBM(Model):
    def fit(self, df, votes):
        import lightgbm as lgb

        params = {"num_threads": 2, "seed": 0, "verbose": -1, "bagging_freq": 1, **self.params}
        rounds, loss = params.pop("rounds"), params.pop("loss")
        y, group = votes.to_numpy(), _season_codes(df)
        params["objective"] = "regression"
        if loss == "softmax":
            params["objective"] = lambda scores, _: _softmax_gradients(scores, y, group)
        self.model = lgb.train(params, lgb.Dataset(self.inputs(df), y), rounds)
        return self

    def predict(self, df):
        return self.model.predict(self.inputs(df))


class CatBoost(Model):
    def fit(self, df, votes):
        from catboost import CatBoost as Booster
        from catboost import Pool

        params = {**self.params}
        loss = {"softmax": "QuerySoftMax", "regression": "RMSE"}[params.pop("loss")]
        pool = Pool(self.inputs(df), votes.to_numpy(), group_id=_season_codes(df))
        self.model = Booster({
            "loss_function": loss, "thread_count": 2, "random_seed": 0, "verbose": False,
            "allow_writing_files": False, **params,
        }).fit(pool)
        return self

    def predict(self, df):
        return self.model.predict(self.inputs(df))


class Network(Scaled):
    """Neural networks trained on whole seasons, averaged over random starts."""

    def build(self, inputs: int):
        raise NotImplementedError

    def _batch(self, x, group):
        """Seasons x candidates x features, padded, with a mask of real players."""
        import torch

        position = np.array(pd.Series(group).groupby(group).cumcount())
        shape = (group.max() + 1, position.max() + 1)
        padded, mask = np.zeros((*shape, x.shape[1]), "float32"), np.zeros(shape, bool)
        padded[group, position], mask[group, position] = x, True
        return torch.from_numpy(padded), torch.from_numpy(mask), position

    def fit(self, df, votes):
        import torch

        torch.set_num_threads(2)
        device = self.params.get("device", "cpu")
        x, group = self.scale(df, fit=True), _season_codes(df)
        batch, mask, position = self._batch(x, group)
        y = torch.zeros(mask.shape)
        y[group, position] = torch.from_numpy(np.array(votes, "float32"))
        batch, mask, y = batch.to(device), mask.to(device), y.to(device)
        self.networks = []
        for seed in range(self.params["seeds"]):
            torch.manual_seed(seed)
            net = self.build(x.shape[1]).to(device)
            optimizer = torch.optim.AdamW(
                net.parameters(), lr=self.params["lr"], weight_decay=self.params["decay"])
            for _ in range(self.params["epochs"]):
                optimizer.zero_grad()
                scores = net(batch, mask).masked_fill(~mask, -1e9)
                loss = -(y * scores.log_softmax(1)).sum(1).mean()
                loss.backward()
                optimizer.step()
            self.networks.append(net.cpu().eval())
        return self

    def predict(self, df):
        import torch

        group = _season_codes(df)
        batch, mask, position = self._batch(self.scale(df), group)
        with torch.no_grad():
            shares = [n(batch, mask).masked_fill(~mask, -1e9).softmax(1) for n in self.networks]
        return torch.stack(shares).mean(0).numpy()[group, position]


class MLP(Network):
    """Scores each player separately."""

    def build(self, inputs):
        from torch import nn

        width, dropout = self.params["width"], self.params["dropout"]

        class Net(nn.Module):
            def __init__(self):
                super().__init__()
                self.layers = nn.Sequential(
                    nn.Linear(inputs, width), nn.GELU(), nn.Dropout(dropout),
                    nn.Linear(width, width), nn.GELU(), nn.Dropout(dropout), nn.Linear(width, 1))

            def forward(self, x, mask):
                return self.layers(x).squeeze(-1)

        return Net()


class Transformer(Network):
    """Lets every candidate be judged against the others in the same season."""

    def build(self, inputs):
        from torch import nn

        width, dropout = self.params["width"], self.params["dropout"]

        class Net(nn.Module):
            def __init__(self):
                super().__init__()
                self.embed = nn.Linear(inputs, width)
                layer = nn.TransformerEncoderLayer(
                    width, 4, 2 * width, dropout, "gelu", batch_first=True, norm_first=True)
                self.encoder = nn.TransformerEncoder(layer, 1, enable_nested_tensor=False)
                self.out = nn.Linear(width, 1)

            def forward(self, x, mask):
                return self.out(self.encoder(self.embed(x), src_key_padding_mask=~mask)).squeeze(-1)

        return Net()


# Simplest first; ties go to the earlier model.
FAMILIES = {
    "baseline": Baseline, "linear": Linear, "random_forest": RandomForest,
    "xgboost": XGBoost, "lightgbm": LightGBM, "catboost": CatBoost,
    "mlp": MLP, "transformer": Transformer,
}

_BOTH = {"features": ["core", "all"]}
_LOSS = {**_BOTH, "loss": ["regression", "softmax"]}
SEARCH = {  # family -> (settings tried, options)
    "baseline": (11, {"stat": [
        "pie_z", "pts_pg_z", "reb_pg_z", "ast_pg_z", "stl_pg_z", "blk_pg_z", "def_ws_pg_z",
        "def_rating_z", "net_rating_z", "plus_minus_pg_z", "usg_pct_z"]}),
    "linear": (12, {**_BOTH, "l2": [0.003, 0.01, 0.03, 0.1, 0.3, 1.0]}),
    "random_forest": (10, {**_BOTH, "n_estimators": [200], "max_depth": [6, 10, None],
                           "min_samples_leaf": [1, 3, 8], "max_features": ["sqrt", 0.33]}),
    "xgboost": (20, {**_LOSS, "rounds": [100, 200, 400], "eta": [0.03, 0.06, 0.1],
                     "max_depth": [2, 3, 4, 6], "min_child_weight": [0.5, 2, 5],
                     "subsample": [0.6, 0.8], "colsample_bytree": [0.4, 0.8],
                     "lambda": [1, 5, 20]}),
    "lightgbm": (20, {**_LOSS, "rounds": [100, 200, 400], "learning_rate": [0.03, 0.06, 0.1],
                      "num_leaves": [4, 8, 16, 31], "min_data_in_leaf": [5, 15, 40],
                      "min_sum_hessian_in_leaf": [0.01, 0.5], "bagging_fraction": [0.6, 0.8],
                      "feature_fraction": [0.4, 0.8], "lambda_l2": [1, 5, 20]}),
    "catboost": (10, {**_LOSS, "iterations": [150, 300], "learning_rate": [0.03, 0.06, 0.1],
                      "depth": [3, 4, 6], "l2_leaf_reg": [3, 10, 30]}),
    "mlp": (12, {**_BOTH, "width": [16, 32, 64], "dropout": [0.1, 0.3, 0.5],
                 "decay": [0.01, 0.1, 0.5], "lr": [0.003, 0.01], "epochs": [50, 100, 200],
                 "seeds": [3]}),
    "transformer": (6, {**_BOTH, "width": [16, 32], "dropout": [0.1, 0.3], "decay": [0.01, 0.1],
                        "lr": [0.002, 0.005], "epochs": [40, 80], "seeds": [2]}),
}

# Second round for the closest challengers. The linear model gets every setting
# in a wider range instead: its best ROY setting was at the edge of the first.
DEEP_SEARCH = {
    "linear": (16, {**_BOTH, "l2": [0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0]}),
    **{family: (60, SEARCH[family][1]) for family in ("xgboost", "lightgbm", "mlp")},
    "transformer": (40, SEARCH["transformer"][1]),  # of 64 possible
}


def make(family: str, award: str, settings: dict) -> Model:
    return FAMILIES[family](award, **settings)


def sample_settings(family: str, seed: int = 0, deep: bool = False) -> list[dict]:
    """A repeatable random draw of distinct settings to try.

    For the challengers, the deep draw starts with the settings of the first round.
    """
    count, options = (DEEP_SEARCH if deep else SEARCH)[family]
    rng, tried = np.random.default_rng(seed), []
    while len(tried) < count:
        draw = {k: v[rng.integers(len(v))] for k, v in options.items()}
        if draw not in tried:
            tried.append(draw)
    return tried
