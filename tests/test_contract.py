"""Smoke-тесты контракта волны 0: данные, сплит, метрики (src/rec)."""
import pandas as pd
import pytest

from rec import (
    COLS,
    Recommender,
    load_items,
    load_ratings,
    ranking_eval,
    train_test_split_ratings,
)
from rec.metrics import mae, precision_at_k, recall_at_k, rmse

DATA_DIR = "data/ml-latest-small"


class DummyModel:
    """Фиксированная модель: всем пользователям один и тот же список."""

    name = "dummy"

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> "DummyModel":
        return self

    def recommend(self, user_id: int, k: int = 10, exclude_seen: bool = True) -> list[tuple[int, float]]:
        recs = [(1, 9.0), (2, 8.0), (3, 7.0)]
        return recs[:k]


def make_ratings(rows: list[tuple[int, int, float, int]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows, columns=COLS)


class TestLoad:
    def test_load_ratings_columns_and_dtypes(self):
        ratings = load_ratings(DATA_DIR)
        assert list(ratings.columns) == COLS
        assert str(ratings["user_id"].dtype) == "int64"
        assert str(ratings["item_id"].dtype) == "int64"
        assert str(ratings["rating"].dtype) == "float64"
        assert str(ratings["timestamp"].dtype) == "int64"
        assert len(ratings) > 0

    def test_load_items_columns_and_dtypes(self):
        items = load_items(DATA_DIR)
        assert list(items.columns) == ["item_id", "title", "genres"]
        assert str(items["item_id"].dtype) == "int64"
        assert len(items) > 0
        # жанры соединены '|'
        assert items["genres"].str.contains("|").any()


class TestSplit:
    def test_split_reproducible_same_seed(self):
        ratings = load_ratings(DATA_DIR)
        train1, test1 = train_test_split_ratings(ratings, seed=42)
        train2, test2 = train_test_split_ratings(ratings, seed=42)
        pd.testing.assert_frame_equal(test1, test2)
        pd.testing.assert_frame_equal(train1, train2)

    def test_split_no_leakage_and_cover(self):
        ratings = make_ratings(
            [(1, i, 4.0, 0) for i in range(10)]
            + [(2, i, 3.0, 0) for i in range(4)]  # 4 < min_user_ratings=5
        )
        train, test = train_test_split_ratings(ratings, test_size=0.2, seed=0)
        # user 2 целиком в train
        assert sum(train["user_id"] == 2) == 4
        assert sum(test["user_id"] == 2) == 0
        # user 1: 20% = 2 в test
        assert sum(test["user_id"] == 1) == 2
        assert sum(train["user_id"] == 1) == 8
        # объединение без потерь и без пересечений
        assert len(train) + len(test) == len(ratings)
        assert set(train.index) & set(test.index) == set()


class TestMetrics:
    def test_rmse_mae_toy(self):
        assert rmse([3.0, 5.0], [4.0, 3.0]) == pytest.approx((2.5) ** 0.5)
        assert mae([3.0, 5.0], [4.0, 3.0]) == pytest.approx(1.5)

    def test_precision_at_k_toy(self):
        recommended = {1: [10, 20, 30, 40], 2: [50, 60]}
        relevant = {1: {20, 40, 60}, 2: {60, 70}}
        # user1: 2 хита из 4 → 0.5; user2: 1 из 2 → 0.5
        assert precision_at_k(recommended, relevant, k=4) == pytest.approx(0.5)

    def test_precision_at_k_truncates_to_k(self):
        recommended = {1: [10, 20, 30, 40]}
        relevant = {1: {30, 40}}
        # k=2: только [10, 20], хитов нет
        assert precision_at_k(recommended, relevant, k=2) == pytest.approx(0.0)
        # k=4: 2 хита из 4 → 0.5
        assert precision_at_k(recommended, relevant, k=4) == pytest.approx(0.5)

    def test_recall_at_k_toy(self):
        recommended = {1: [10, 20, 30, 40], 2: [50, 60]}
        relevant = {1: {20, 40, 60}, 2: {60, 70}}
        # user1: 2/3; user2: 1/2; среднее 7/12
        assert recall_at_k(recommended, relevant, k=4) == pytest.approx(7 / 12)

    def test_recall_at_k_zero_when_no_relevant(self):
        assert recall_at_k({1: [10]}, {1: set()}, k=5) == 0.0


class TestRankingEval:
    def test_ranking_eval_with_dummy_model(self):
        # dummy рекомендует [1,2,3]; relevant у user 10: {1,3}, у user 20: {5}
        train = make_ratings([(10, 1, 5.0, 0), (10, 3, 4.5, 0), (20, 5, 4.0, 0)])
        test = make_ratings([(10, 1, 5.0, 0), (10, 3, 4.0, 0), (20, 5, 4.0, 0)])
        model = DummyModel().fit(train)
        scores = ranking_eval(model, train, test, k=3, threshold=4.0)
        # user10: P=2/3, R=1.0; user20: P=0/3, R=0.0
        assert scores["precision@3"] == pytest.approx((2 / 3 + 0.0) / 2)
        assert scores["recall@3"] == pytest.approx(0.5)

    def test_recommender_protocol_accepts_dummy(self):
        # контракт: DummyModel структурно удовлетворяет Recommender
        model: Recommender = DummyModel()
        assert model.name == "dummy"
        assert model.recommend(1, 2) == [(1, 9.0), (2, 8.0)]
