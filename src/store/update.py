"""Недельное обновление: данные → модель → top-N рекомендации → реестр.

Точка входа — `refresh`: читает ratings.csv/movies.csv из data_dir,
поднимает их в Store, обучает модель на всех оценках и сохраняет
top-N для активных пользователей (>= MIN_ACTIVE_RATINGS оценок).
"""
from __future__ import annotations

import time
from collections.abc import Callable

import pandas as pd

from rec.base import Recommender
from rec.data import load_items, load_ratings
from store.db import Store

MIN_ACTIVE_RATINGS = 5

ModelFactory = Callable[[pd.DataFrame, pd.DataFrame], Recommender]


def refresh(
    store: Store,
    data_dir: str = "data/ml-latest-small",
    model_factory: ModelFactory | None = None,
    model_name: str = "hybrid",
    k: int = 10,
    active_users_limit: int | None = None,
) -> dict:
    """Полный цикл недельного обновления.

    Args:
        store: хранилище (схема уже создана при init).
        data_dir: каталог с ratings.csv и movies.csv.
        model_factory: callable(train, items) -> обученный Recommender;
            None → ленивый ``rec.factory.build_default``.
        model_name: имя модели для рекомендаций и реестра.
        k: размер top-N на пользователя.
        active_users_limit: ограничить число пользователей с рекомендациями
            (первые N по возрастанию user_id); None → без ограничения.

    Returns:
        Сводка ``{users, items, ratings, trained, seconds}``, где
        ``trained`` — число пользователей, для которых записаны top-N.
    """
    started = time.perf_counter()

    ratings = load_ratings(data_dir)
    items = load_items(data_dir)
    store.upsert_ratings(ratings)
    store.upsert_items(items)

    if model_factory is not None:
        model = model_factory(ratings, items)
    else:
        try:
            from rec.factory import build_default
        except ImportError as exc:
            raise ImportError(
                "rec.factory.build_default недоступен: передайте model_factory "
                "или создайте src/rec/factory.py с функцией build_default(train, items)"
            ) from exc
        model = build_default(ratings, items)

    counts = ratings.groupby("user_id").size().to_frame("n").reset_index()
    active_mask = counts["n"] >= MIN_ACTIVE_RATINGS
    active_users = sorted(int(u) for u in counts.loc[active_mask, "user_id"])
    if active_users_limit is not None:
        active_users = active_users[:active_users_limit]

    trained = 0
    for user_id in active_users:
        top = model.recommend(user_id, k=k)
        if top:
            store.save_recommendations(user_id, top, model_name)
            trained += 1

    store.register_model(
        model_name,
        params={
            "k": k,
            "data_dir": data_dir,
            "min_active_ratings": MIN_ACTIVE_RATINGS,
            "n_users": int(counts.shape[0]),
            "n_items": int(items.shape[0]),
            "n_ratings": int(ratings.shape[0]),
        },
        metrics=None,
    )

    return {
        "users": int(counts.shape[0]),
        "items": int(items.shape[0]),
        "ratings": int(ratings.shape[0]),
        "trained": trained,
        "seconds": round(time.perf_counter() - started, 3),
    }
