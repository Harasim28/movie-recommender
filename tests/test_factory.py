"""Тесты rec.factory.build_default на игрушечных данных."""
import pandas as pd

from rec.data import COLS
from rec.factory import build_default

ITEM_GENRES = ["Action|Adventure", "Comedy|Drama", "Sci-Fi|Thriller", "Crime|Drama"]


def make_items() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "item_id": range(1, 13),
            "title": [f"Movie {i} (199{i % 10})" for i in range(1, 13)],
            "genres": [ITEM_GENRES[i % len(ITEM_GENRES)] for i in range(1, 13)],
        }
    )


def make_ratings() -> pd.DataFrame:
    rows = []
    for user in range(1, 7):
        for item in range(1, 13):
            # Каждый пользователь не видит треть каталога — есть что рекомендовать;
            # оценка зависит в основном от айтема, чтобы item_cf получал
            # осмысленные (не вырожденные) близости.
            if (user + item) % 3 == 0:
                continue
            rating = 2.0 + 0.7 * (item % 4) + 0.2 * (user % 3)
            rows.append((user, item, rating, 1_000_000 + user * 100 + item))
    return pd.DataFrame(rows, columns=list(COLS))


def seen_items(ratings: pd.DataFrame, user_id: int) -> set[int]:
    frame = ratings[ratings["user_id"] == user_id]
    return set(frame["item_id"])


def test_build_default_name_is_hybrid():
    model = build_default(make_ratings(), make_items())
    assert model.name == "hybrid"


def test_recommend_non_empty_and_excludes_seen():
    ratings = make_ratings()
    model = build_default(ratings, make_items())
    recs = model.recommend(1, k=10)
    assert recs, "у пользователя 1 есть непросмотренные айтемы — рекомендации нужны"
    items = [item_id for item_id, _score in recs]
    assert len(set(items)) == len(items)
    assert not set(items) & seen_items(ratings, 1)
    scores = [score for _item_id, score in recs]
    assert scores == sorted(scores, reverse=True)


def test_custom_single_component_weights():
    model = build_default(make_ratings(), make_items(), weights={"item_cf": 1.0})
    assert model.name == "hybrid"
    assert model.recommend(1, k=5)
