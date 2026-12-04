"""API-тесты на tmp SQLite с заранее заполненными данными (без обучения)."""
import importlib

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from store.db import Store

ITEMS = pd.DataFrame(
    {
        "item_id": [1, 2, 3, 4, 5],
        "title": [
            "Toy Story (1995)",
            "Jumanji (1995)",
            "Heat (1995)",
            "Aliens (1986)",
            "Toy Story 2 (1999)",
        ],
        "genres": [
            "Animation|Children's",
            "Adventure|Children's",
            "Action|Crime",
            "Action|Sci-Fi",
            "Animation|Children's",
        ],
    }
)
RATINGS = pd.DataFrame(
    [
        (1, 1, 5.0, 887_000_000),
        (1, 3, 4.0, 887_000_100),
        (2, 1, 3.0, 887_000_200),
        (2, 2, 4.5, 887_000_300),
        (2, 4, 5.0, 887_000_400),
    ],
    columns=["user_id", "item_id", "rating", "timestamp"],
)
RECS_USER_1 = [(2, 0.9), (5, 0.8), (4, 0.7)]


@pytest.fixture()
def db_path(tmp_path):
    return tmp_path / "movie_rec.db"


@pytest.fixture()
def seeded_store(db_path):
    store = Store(str(db_path))
    store.upsert_items(ITEMS)
    store.upsert_ratings(RATINGS)
    store.save_recommendations(1, RECS_USER_1, "hybrid")
    store.register_model(
        "hybrid", params={"k": 3}, metrics={"rmse": 0.91, "mae": 0.72}
    )
    return store


@pytest.fixture()
def client(db_path, seeded_store, monkeypatch):
    monkeypatch.delenv("MOVIE_REC_ADMIN_TOKEN", raising=False)
    app = create_app(store_path=str(db_path), model="hybrid")
    return TestClient(app)


class TestHealth:
    def test_ok_with_counts(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["counts"] == {
            "users": 2,
            "items": 5,
            "ratings": len(RATINGS),
            "recommendations": 3,
            "models": 1,
        }


class TestRecommendations:
    def test_known_user(self, client):
        response = client.get("/users/1/recommendations")
        assert response.status_code == 200
        body = response.json()
        assert body["user_id"] == 1
        assert body["model"] == "hybrid"
        assert body["k"] == 10
        assert [item["item_id"] for item in body["items"]] == [2, 5, 4]
        assert [item["rank"] for item in body["items"]] == [1, 2, 3]

    def test_k_limits_items(self, client):
        body = client.get("/users/1/recommendations", params={"k": 2}).json()
        assert len(body["items"]) == 2
        assert body["k"] == 2

    def test_unknown_user_404(self, client):
        response = client.get("/users/9999/recommendations")
        assert response.status_code == 404

    def test_user_without_recommendations_returns_empty(self, client):
        # Пользователь 2 есть в ratings, но рекомендаций для него не сохраняли.
        response = client.get("/users/2/recommendations")
        assert response.status_code == 200
        assert response.json()["items"] == []


class TestItems:
    def test_get_existing(self, client):
        response = client.get("/items/1")
        assert response.status_code == 200
        body = response.json()
        assert body["title"] == "Toy Story (1995)"
        assert body["item_id"] == 1

    def test_get_missing_404(self, client):
        assert client.get("/items/99999").status_code == 404

    def test_search_by_title(self, client):
        body = client.get("/items", params={"query": "Toy"}).json()
        assert [item["item_id"] for item in body["items"]] == [1, 5]

    def test_search_limit(self, client):
        body = client.get("/items", params={"query": "", "limit": 2}).json()
        assert [item["item_id"] for item in body["items"]] == [1, 2]
        assert body["limit"] == 2

    def test_search_no_match(self, client):
        body = client.get("/items", params={"query": "Nonexistent"}).json()
        assert body["items"] == []


class TestRatings:
    def test_post_rating_upserts(self, client, db_path):
        response = client.post(
            "/ratings",
            json={"user_id": 3, "item_id": 2, "rating": 4.5, "timestamp": 123},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["rating"] == 4.5
        assert body["timestamp"] == 123
        ratings = Store(str(db_path)).get_ratings(user_id=3)
        assert len(ratings) == 1
        assert float(ratings.iloc[0]["rating"]) == 4.5

    def test_rating_out_of_range_422(self, client):
        for rating in (0.4, 5.5, 0.0, 6.0):
            response = client.post(
                "/ratings", json={"user_id": 3, "item_id": 2, "rating": rating}
            )
            assert response.status_code == 422, rating

    def test_missing_field_422(self, client):
        response = client.post("/ratings", json={"user_id": 3, "item_id": 2})
        assert response.status_code == 422


class TestMetrics:
    def test_models_with_metrics(self, client):
        response = client.get("/metrics")
        assert response.status_code == 200
        models = response.json()["models"]
        assert [model["name"] for model in models] == ["hybrid"]
        assert models[0]["metrics"]["rmse"] == pytest.approx(0.91)


class TestAdminRefresh:
    def test_no_token_env_503(self, client, monkeypatch):
        monkeypatch.delenv("MOVIE_REC_ADMIN_TOKEN", raising=False)
        response = client.post("/admin/refresh")
        assert response.status_code == 503

    def test_wrong_token_401(self, client, monkeypatch):
        monkeypatch.setenv("MOVIE_REC_ADMIN_TOKEN", "secret")
        response = client.post("/admin/refresh", headers={"X-Admin-Token": "wrong"})
        assert response.status_code == 401

    def test_missing_token_header_401(self, client, monkeypatch):
        monkeypatch.setenv("MOVIE_REC_ADMIN_TOKEN", "secret")
        response = client.post("/admin/refresh")
        assert response.status_code == 401

    def test_valid_token_runs_refresh(self, client, monkeypatch):
        monkeypatch.setenv("MOVIE_REC_ADMIN_TOKEN", "secret")
        calls = {}

        def fake_refresh(store, data_dir, model_factory, model_name, k):
            calls["args"] = (data_dir, model_name, k)
            return {"trained": 3, "seconds": 0.1}

        update = importlib.import_module("store.update")
        monkeypatch.setattr(update, "refresh", fake_refresh)
        response = client.post(
            "/admin/refresh",
            headers={"X-Admin-Token": "secret"},
            json={"k": 5, "model_name": "item_cf"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["model_name"] == "item_cf"
        assert body["k"] == 5
        assert body["result"] == {"trained": 3, "seconds": 0.1}
        assert calls["args"] == ("data/ml-latest-small", "item_cf", 5)
