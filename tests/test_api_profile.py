"""Тесты эндпоинта «рекомендации по профилю вкусов» (POST /recommend/by-profile)."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from store.db import Store

ITEMS = pd.DataFrame(
    {
        "item_id": [1, 2, 3, 4, 5, 6],
        "title": [
            "Matrix, The (1999)",
            "Terminator 2 (1991)",
            "Toy Story (1995)",
            "Alien (1979)",
            "Sleepless in Seattle (1993)",
            "Heat (1995)",
        ],
        "genres": [
            "Action|Sci-Fi",
            "Action|Sci-Fi",
            "Animation|Children's",
            "Action|Horror|Sci-Fi",
            "Comedy|Romance",
            "Action|Crime",
        ],
    }
)


@pytest.fixture()
def client(tmp_path):
    db_path = tmp_path / "profile.db"
    store = Store(str(db_path))
    store.upsert_items(ITEMS)
    return TestClient(create_app(store_path=str(db_path)))


def _items(response):
    assert response.status_code == 200, response.text
    return response.json()["items"]


class TestRecommendByProfile:
    def test_shape_and_order(self, client):
        body = _items(client.post("/recommend/by-profile", json={"liked_item_ids": [1], "k": 3}))
        assert len(body) == 3
        assert {"item_id", "score", "title", "year", "genres"} <= set(body[0])
        scores = [item["score"] for item in body]
        assert scores == sorted(scores, reverse=True)

    def test_excludes_liked_items(self, client):
        ids = [item["item_id"] for item in _items(client.post("/recommend/by-profile", json={"liked_item_ids": [1, 2]}))]
        assert 1 not in ids and 2 not in ids

    def test_exclude_item_ids(self, client):
        ids = [
            item["item_id"]
            for item in _items(
                client.post(
                    "/recommend/by-profile",
                    json={"liked_item_ids": [1], "k": 5, "exclude_item_ids": [4]},
                )
            )
        ]
        assert 4 not in ids

    def test_respects_k(self, client):
        assert len(_items(client.post("/recommend/by-profile", json={"liked_item_ids": [1], "k": 1}))) == 1

    def test_empty_liked_rejected(self, client):
        assert client.post("/recommend/by-profile", json={"liked_item_ids": []}).status_code == 422

    def test_unknown_ids_only_is_400(self, client):
        response = client.post("/recommend/by-profile", json={"liked_item_ids": [999_999]})
        assert response.status_code == 400
        assert "не найден" in response.json()["detail"]

    def test_unknown_ids_ignored_when_known_present(self, client):
        body = _items(client.post("/recommend/by-profile", json={"liked_item_ids": [1, 999_999], "k": 2}))
        assert len(body) == 2

    def test_k_bounds(self, client):
        assert client.post("/recommend/by-profile", json={"liked_item_ids": [1], "k": 0}).status_code == 422
        assert client.post("/recommend/by-profile", json={"liked_item_ids": [1], "k": 51}).status_code == 422


class TestCandidateFilter:
    def test_candidates_limit_output(self, client):
        body = _items(client.post("/recommend/by-profile", json={"liked_item_ids": [1], "k": 5, "candidate_item_ids": [3, 5]}))
        assert [item["item_id"] for item in body] <= [3, 5]
        assert len(body) == 2

    def test_unknown_candidates_give_400(self, client):
        response = client.post("/recommend/by-profile", json={"liked_item_ids": [1], "candidate_item_ids": [999_999]})
        assert response.status_code == 400
