"""Тесты матричных разложений: SVDRecommender и ALSRecommender (src/rec/mf.py)."""
import numpy as np
import pandas as pd
import pytest

from rec.data import COLS
from rec.metrics import rmse
from rec.mf import ALSRecommender, SVDRecommender

# Игрушечный датасет: два кластера пользователей с противоположными вкусами.
_GROUP_A = [101, 102, 103, 104]
_GROUP_B = [105, 106, 107, 108]
_RATINGS = {
    1: (_GROUP_A, [5.0, 4.5, 4.0, 5.0]),
    2: (_GROUP_A, [4.0, 4.5, 5.0, 4.5]),
    3: (_GROUP_B, [1.0, 1.5, 2.0, 1.0]),
    4: (_GROUP_B, [2.0, 1.5, 1.0, 2.0]),
}


def make_toy() -> pd.DataFrame:
    rows: list[tuple[int, int, float, int]] = []
    for user_id, (item_ids, marks) in _RATINGS.items():
        for item_id, rating in zip(item_ids, marks, strict=True):
            rows.append((user_id, item_id, rating, 1000))
    return pd.DataFrame.from_records(rows, columns=COLS)


def train_rmse(model, train: pd.DataFrame) -> float:
    preds = model.predict(
        train["user_id"].to_numpy(), train["item_id"].to_numpy()
    )
    return rmse(train["rating"].to_numpy(), preds)


def constant_rmse(train: pd.DataFrame) -> float:
    mean = train["rating"].to_numpy().mean()
    return rmse(train["rating"].to_numpy(), np.full(len(train), mean))


def assert_common_recommend_behavior(model, train: pd.DataFrame) -> None:
    """Общие контракты recommend: без seen, ≤k, убывание score, формат."""
    seen = train[train["user_id"] == 1]["item_id"].tolist()
    recs = model.recommend(1, k=10, exclude_seen=True)
    assert 0 < len(recs) <= 10
    for item_id, score in recs:
        assert isinstance(item_id, int)
        assert isinstance(score, float)
        assert item_id not in seen
    scores = [score for _, score in recs]
    assert scores == sorted(scores, reverse=True)

    recs_k = model.recommend(1, k=2, exclude_seen=True)
    assert len(recs_k) == 2

    recs_with_seen = model.recommend(1, k=10, exclude_seen=False)
    recs_with_seen_ids = {item_id for item_id, _ in recs_with_seen}
    assert set(seen) & recs_with_seen_ids


MODEL_CLASSES = [SVDRecommender, ALSRecommender]


class TestSVDRecommender:
    def test_name_and_fit_returns_self(self):
        model = SVDRecommender()
        train = make_toy()
        assert model.name == "svd"
        assert model.fit(train) is model

    def test_train_rmse_beats_constant_predictor(self):
        train = make_toy()
        model = SVDRecommender(n_components=3, seed=42).fit(train)
        assert train_rmse(model, train) < constant_rmse(train)

    def test_recommend_common_contract(self):
        train = make_toy()
        model = SVDRecommender(n_components=3, seed=42).fit(train)
        assert_common_recommend_behavior(model, train)

    def test_deterministic_same_seed(self):
        train = make_toy()
        recs1 = SVDRecommender(n_components=3, seed=7).fit(train).recommend(1, k=4)
        recs2 = SVDRecommender(n_components=3, seed=7).fit(train).recommend(1, k=4)
        assert recs1 == recs2

    def test_predict_unknown_user_and_item(self):
        train = make_toy()
        model = SVDRecommender(n_components=3, seed=42).fit(train)
        preds = model.predict(999, [101, 9999])
        assert preds.shape == (2,)
        assert np.all(np.isfinite(preds))
        recs = model.recommend(999, k=3)
        assert 0 < len(recs) <= 3

    def test_items_df_extends_catalog(self):
        train = make_toy()
        items = pd.DataFrame(
            {"item_id": _GROUP_A + _GROUP_B + [109], "title": ["t"] * 9, "genres": ["g"] * 9}
        )
        model = SVDRecommender(n_components=3, seed=42).fit(train, items)
        recs = model.recommend(1, k=10)
        assert 109 in {item_id for item_id, _ in recs}


class TestALSRecommender:
    def test_name_and_fit_returns_self(self):
        model = ALSRecommender()
        train = make_toy()
        assert model.name == "als"
        assert model.fit(train) is model

    def test_train_rmse_beats_constant_predictor(self):
        train = make_toy()
        model = ALSRecommender(n_factors=4, n_epochs=10, reg=0.1, seed=42).fit(train)
        assert train_rmse(model, train) < constant_rmse(train)

    def test_recommend_common_contract(self):
        train = make_toy()
        model = ALSRecommender(n_factors=4, seed=42).fit(train)
        assert_common_recommend_behavior(model, train)

    def test_deterministic_same_seed(self):
        train = make_toy()
        recs1 = ALSRecommender(n_factors=4, seed=7).fit(train).recommend(1, k=4)
        recs2 = ALSRecommender(n_factors=4, seed=7).fit(train).recommend(1, k=4)
        assert recs1 == recs2

    def test_predict_unknown_user(self):
        train = make_toy()
        model = ALSRecommender(n_factors=4, seed=42).fit(train)
        preds = model.predict(999, [101, 102])
        assert preds.shape == (2,)
        assert np.all(np.isfinite(preds))
        recs = model.recommend(999, k=3)
        assert 0 < len(recs) <= 3


@pytest.mark.parametrize("model_cls", MODEL_CLASSES)
def test_models_satisfy_recommender_protocol(model_cls):
    """Структурная проверка контракта Recommender из rec.base."""
    instance = model_cls()
    assert hasattr(instance, "name") and isinstance(instance.name, str)
    assert callable(instance.fit)
    assert callable(instance.recommend)
