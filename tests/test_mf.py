"""Тесты матричных разложений: SVDRecommender и ALSRecommender (src/rec/mf.py)."""
import numpy as np
import pandas as pd
import pytest

from rec.data import COLS
from rec.metrics import precision_at_k, relevant_from_test, rmse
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


def make_popularity_split() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Toy с популярностным сдвигом: (train, test) с per-user holdout.

    Два кластера пользователей (1-6 и 7-12) со своими вкусовыми айтемами
    (101-118 / 201-218, рейтинги ~4.0-4.8 с неаддитивным шумом) и 12 нишевых
    айтемов (301-312), каждый с единственной оценкой 5.0. У единожды
    оценённого айтема item_bias раздувается до ~+1.5 — сырые предсказания
    выдают его в top-k всем пользователям.
    """
    rng = np.random.default_rng(11)
    rows: list[tuple[int, int, float, int]] = []
    users = list(range(1, 13))
    group_a, group_b = users[:6], users[6:]
    for gid, grp, base in [
        (101, group_a, 4.0),
        (111, group_a, 4.5),
        (201, group_b, 4.0),
        (211, group_b, 4.5),
    ]:
        for i in range(8):
            item_id = gid + i
            for user_id in grp:
                noise = float(np.round(rng.uniform(-0.3, 0.3), 1))
                rows.append((user_id, item_id, round(base + noise, 1), 1000))
    for j, rater in enumerate(users):
        rows.append((rater, 301 + j, 5.0, 1000))
    toy = pd.DataFrame.from_records(rows, columns=COLS)
    taste_ids = (
        list(range(101, 109)) + list(range(111, 119))
        + list(range(201, 209)) + list(range(211, 219))
    )
    split_rng = np.random.default_rng(5)
    test_idx: list[int] = []
    for user_id in users:
        taste = toy[(toy["user_id"] == user_id) & (toy["item_id"].isin(taste_ids))]
        test_idx.extend(int(i) for i in split_rng.choice(taste.index.to_numpy(), size=2, replace=False))
    test = pd.DataFrame(toy.loc[test_idx]).copy()
    train = pd.DataFrame(toy.drop(index=test_idx)).copy()
    return train, test


def make_sparse_low_rank_toy() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Разреженный low-rank toy (rank 2 + шум) с per-user holdout.

    По 10 случайных айтемов на пользователя из 60: разреженность — как на
    реальных данных, где ALS-чередование не раздувает неограниченные
    направления факторов (на плотном toy тест-RMSE взрывается до ~3.4).
    """
    rng = np.random.default_rng(3)
    n_users, n_items, per_user, noise = 50, 60, 10, 0.2
    user_f = rng.uniform(0.6, 1.2, (n_users, 2))
    item_f = rng.uniform(0.8, 1.4, (n_items, 2))
    rows: list[tuple[int, int, float, int]] = []
    for user_id in range(1, n_users + 1):
        for i in rng.choice(n_items, size=per_user, replace=False):
            rating = 1.5 + user_f[user_id - 1] @ item_f[i] + rng.normal(0, noise)
            rows.append((user_id, i + 1, round(float(np.clip(rating, 0.5, 5.0)), 1), 1000))
    toy = pd.DataFrame.from_records(rows, columns=COLS)
    hold_idx = list(toy.groupby("user_id").tail(2).index)
    train = pd.DataFrame(toy.drop(index=hold_idx)).reset_index(drop=True)
    test = pd.DataFrame(toy.loc[hold_idx]).reset_index(drop=True)
    return train, test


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


class TestSVDRankingModes:
    """Режимы ранжирования SVD: raw (сырые предсказания) vs normalized."""

    def test_default_ranking_is_normalized(self):
        model = SVDRecommender()
        assert model.ranking == "normalized"
        train, _ = make_popularity_split()
        recs_default = SVDRecommender(n_components=4, seed=42).fit(train).recommend(1, k=4)
        recs_explicit = (
            SVDRecommender(n_components=4, seed=42, ranking="normalized")
            .fit(train)
            .recommend(1, k=4)
        )
        assert recs_default == recs_explicit

    def test_invalid_ranking_mode_raises(self):
        with pytest.raises(ValueError, match="ranking"):
            SVDRecommender(ranking="bogus")

    def test_normalized_changes_order_vs_raw_on_popularity_data(self):
        train, _ = make_popularity_split()
        raw_ids = [
            item_id
            for item_id, _ in SVDRecommender(n_components=4, seed=42, ranking="raw")
            .fit(train)
            .recommend(1, k=10)
        ]
        norm_ids = [
            item_id
            for item_id, _ in SVDRecommender(n_components=4, seed=42, ranking="normalized")
            .fit(train)
            .recommend(1, k=10)
        ]
        # raw: top-k забит нишевыми айтемами с одной оценкой 5.0 (301-312)
        assert set(raw_ids) <= set(range(301, 313))
        # normalized: нишевый мусор вытеснен вкусовыми айтемами, порядок другой
        assert not (set(norm_ids) & set(range(301, 313)))
        assert set(norm_ids) != set(raw_ids)

    def test_normalized_precision_beats_raw(self):
        train, test = make_popularity_split()
        relevant = relevant_from_test(test)
        precisions = {}
        for mode in ("raw", "normalized"):
            model = SVDRecommender(n_components=4, seed=42, ranking=mode).fit(train)
            recommended = {
                int(user_id): [item_id for item_id, _ in model.recommend(int(user_id), 10)]
                for user_id in relevant
            }
            precisions[mode] = precision_at_k(recommended, relevant, k=10)
        assert precisions["normalized"] > precisions["raw"]

    def test_normalized_deterministic_same_seed(self):
        train, _ = make_popularity_split()
        recs1 = SVDRecommender(n_components=4, seed=7).fit(train).recommend(1, k=4)
        recs2 = SVDRecommender(n_components=4, seed=7).fit(train).recommend(1, k=4)
        assert recs1 == recs2

    def test_predict_identical_across_ranking_modes(self):
        """Режим ранжирования не меняет predict: fit и предсказания одинаковы."""
        train = make_toy()
        raw = SVDRecommender(n_components=3, seed=42, ranking="raw").fit(train)
        normalized = SVDRecommender(n_components=3, seed=42, ranking="normalized").fit(train)
        user_ids = train["user_id"].to_numpy()
        item_ids = train["item_id"].to_numpy()
        np.testing.assert_allclose(raw.predict(user_ids, item_ids), normalized.predict(user_ids, item_ids))


class TestALSDefaults:
    """Дефолты ALS из grid-поиска на ml-latest-small: без переобучения."""

    def test_defaults_are_grid_best(self):
        model = ALSRecommender()
        assert (model.n_factors, model.n_epochs, model.reg) == (10, 10, 0.5)

    def test_defaults_small_train_test_gap_on_toy(self):
        train, test = make_sparse_low_rank_toy()
        model = ALSRecommender().fit(train)
        train_value = train_rmse(model, train)
        test_value = train_rmse(model, test)
        assert test_value - train_value < 0.2
        assert test_value < 0.4


@pytest.mark.parametrize("model_cls", MODEL_CLASSES)
def test_models_satisfy_recommender_protocol(model_cls):
    """Структурная проверка контракта Recommender из rec.base."""
    instance = model_cls()
    assert hasattr(instance, "name") and isinstance(instance.name, str)
    assert callable(instance.fit)
    assert callable(instance.recommend)
