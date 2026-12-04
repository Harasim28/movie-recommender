"""Тесты SQLite-хранилища (store.db) и недельного обновления (store.update)."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

from store.db import Store
from store.update import MIN_ACTIVE_RATINGS, refresh


class DummyRecommender:
    """Фиксированный топ-k без обучения: item_id = 100..100+k-1, score убывает."""

    name = "dummy"

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> DummyRecommender:
        return self

    def recommend(
        self,
        user_id: int,
        k: int = 10,
        exclude_seen: bool = True,
    ) -> list[tuple[int, float]]:
        return [(100 + i, round(1.0 - 0.01 * i, 2)) for i in range(k)]


def dummy_factory(train: pd.DataFrame, items: pd.DataFrame) -> DummyRecommender:
    return DummyRecommender()


def _ratings_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "user_id": [1, 1, 1, 2, 2, 2],
            "item_id": [10, 11, 12, 10, 11, 13],
            "rating": [4.0, 3.5, 5.0, 2.5, 3.0, 4.5],
            "timestamp": [100, 101, 102, 103, 104, 105],
        }
    )


def _items_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "item_id": [10, 11, 12, 13],
            "title": ["Alpha (1999)", "Beta (2001)", "Gamma", "Delta (2020)"],
            "genres": ["Action", "Drama|Comedy", "Sci-Fi", "Thriller"],
        }
    )


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "test.db")


@pytest.fixture()
def toy_data_dir(tmp_path: Path) -> str:
    """Каталог с ratings.csv/movies.csv: пользователи 1,2 активные, 3 — нет."""
    data_dir = tmp_path / "ml"
    data_dir.mkdir()
    ratings = pd.DataFrame(
        {
            "userId": [1] * 6 + [2] * 6 + [3] * 3,
            "movieId": [10, 11, 12, 13, 14, 15] * 2 + [10, 11, 12],
            "rating": [4.0, 3.5, 5.0, 3.0, 4.5, 2.0] * 2 + [1.0, 2.0, 3.0],
            "timestamp": list(range(15)),
        }
    )
    ratings.to_csv(data_dir / "ratings.csv", index=False)
    movies = pd.DataFrame(
        {
            "movieId": [10, 11, 12, 13, 14, 15],
            "title": [
                "Alpha (1999)",
                "Beta (2001)",
                "Gamma",
                "Delta (2020)",
                "Epsilon (2010)",
                "Zeta",
            ],
            "genres": ["Action", "Drama", "Comedy", "Thriller", "Sci-Fi", "Action|Drama"],
        }
    )
    movies.to_csv(data_dir / "movies.csv", index=False)
    return str(data_dir)


def test_schema_created_twice(tmp_path: Path) -> None:
    path = tmp_path / "twice.db"
    Store(path)
    store = Store(path)  # повторный init — идемпотентная схема
    conn = sqlite3.connect(store.path)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
    finally:
        conn.close()
    assert {"users", "items", "ratings", "recommendations", "models"} <= tables


def test_upsert_ratings_idempotent(store: Store) -> None:
    df = _ratings_df()
    store.upsert_ratings(df)
    store.upsert_ratings(df)  # повторный upsert не дублирует
    assert len(store.get_ratings()) == 6
    assert store.get_user_rating_count(1) == 3
    assert store.get_user_rating_count(2) == 3
    assert store.get_user_rating_count(999) == 0
    conn = sqlite3.connect(store.path)
    try:
        users = {row[0] for row in conn.execute("SELECT user_id FROM users").fetchall()}
    finally:
        conn.close()
    assert users == {1, 2}


def test_upsert_items_idempotent_and_year(store: Store) -> None:
    df = _items_df()
    store.upsert_items(df)
    store.upsert_items(df)  # повторный upsert не дублирует
    conn = sqlite3.connect(store.path)
    try:
        rows = conn.execute("SELECT item_id, title, year FROM items ORDER BY item_id").fetchall()
    finally:
        conn.close()
    assert rows == [
        (10, "Alpha (1999)", 1999),
        (11, "Beta (2001)", 2001),
        (12, "Gamma", None),
        (13, "Delta (2020)", 2020),
    ]


def test_get_ratings_for_user(store: Store) -> None:
    store.upsert_ratings(_ratings_df())
    user_df = store.get_ratings(user_id=1)
    assert list(user_df.columns) == ["user_id", "item_id", "rating", "timestamp"]
    assert len(user_df) == 3
    assert set(user_df["item_id"]) == {10, 11, 12}


def test_recommendations_rank_order(store: Store) -> None:
    store.save_recommendations(1, [(5, 0.5), (4, 0.4), (3, 0.3)], "m1")
    recs = store.get_recommendations(1, model="m1")
    assert [r["rank"] for r in recs] == [1, 2, 3]
    assert [r["item_id"] for r in recs] == [5, 4, 3]
    assert [r["score"] for r in recs] == [0.5, 0.4, 0.3]
    assert all(r["model"] == "m1" for r in recs)
    # фильтр по другой модели — пусто
    assert store.get_recommendations(1, model="m2") == []


def test_save_recommendations_replaces(store: Store) -> None:
    store.save_recommendations(1, [(5, 0.5), (4, 0.4)], "m1")
    store.save_recommendations(1, [(9, 0.9)], "m1")  # старый top-N заменён
    recs = store.get_recommendations(1, model="m1")
    assert len(recs) == 1
    assert recs[0]["item_id"] == 9
    assert recs[0]["rank"] == 1


def test_clear_recommendations(store: Store) -> None:
    store.save_recommendations(1, [(5, 0.5)], "m1")
    store.save_recommendations(1, [(6, 0.6)], "m2")
    store.save_recommendations(2, [(7, 0.7)], "m1")
    store.clear_recommendations(user_id=1, model="m1")
    assert store.get_recommendations(1, model="m1") == []
    assert len(store.get_recommendations(1, model="m2")) == 1
    store.clear_recommendations(model="m1")
    assert store.get_recommendations(2, model="m1") == []
    store.clear_recommendations()
    assert store.get_recommendations(1, model="m2") == []


def test_model_registry(store: Store) -> None:
    store.register_model("hybrid", params={"k": 10}, metrics={"rmse": 0.9})
    store.register_model("dummy", params={"k": 3})
    hybrid = store.get_model("hybrid")
    assert hybrid is not None
    assert hybrid["params"] == {"k": 10}
    assert hybrid["metrics"] == {"rmse": 0.9}
    assert hybrid["trained_at"]
    names = [m["name"] for m in store.list_models()]
    assert names == ["dummy", "hybrid"]
    # перерегистрация обновляет, а не дублирует
    store.register_model("dummy", params={"k": 5})
    assert len(store.list_models()) == 2
    dummy = store.get_model("dummy")
    assert dummy is not None
    assert dummy["params"] == {"k": 5}
    assert store.get_model("missing") is None


def test_refresh_with_dummy_factory(store: Store, toy_data_dir: str) -> None:
    summary = refresh(
        store,
        data_dir=toy_data_dir,
        model_factory=dummy_factory,
        model_name="dummy",
        k=3,
    )
    assert summary["users"] == 3
    assert summary["items"] == 6
    assert summary["ratings"] == 15
    assert summary["trained"] == 2  # пользователи 1 и 2 (>= 5 оценок)
    assert summary["seconds"] >= 0
    recs = store.get_recommendations(1, model="dummy")
    assert [r["rank"] for r in recs] == [1, 2, 3]
    assert [r["item_id"] for r in recs] == [100, 101, 102]
    assert [r["score"] for r in recs] == [1.0, 0.99, 0.98]
    # неактивный пользователь без рекомендаций
    assert store.get_recommendations(3, model="dummy") == []
    # данные подняты в хранилище
    assert len(store.get_ratings()) == 15
    assert store.get_user_rating_count(1) == 6
    model = store.get_model("dummy")
    assert model is not None
    assert model["params"]["k"] == 3
    assert model["params"]["min_active_ratings"] == MIN_ACTIVE_RATINGS


def test_refresh_active_users_limit(store: Store, toy_data_dir: str) -> None:
    summary = refresh(
        store,
        data_dir=toy_data_dir,
        model_factory=dummy_factory,
        k=2,
        active_users_limit=1,
    )
    assert summary["trained"] == 1
    assert len(store.get_recommendations(1, model="hybrid")) == 2
    assert store.get_recommendations(2, model="hybrid") == []


def test_refresh_without_factory_raises_clear_error(
    store: Store,
    toy_data_dir: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "rec.factory", None)  # import rec.factory → ImportError
    with pytest.raises(ImportError, match="model_factory"):
        refresh(store, data_dir=toy_data_dir)
