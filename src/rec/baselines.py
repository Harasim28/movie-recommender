"""Наивные бейзлайны для честного сравнения: популярность и случай.

Обе модели не смотрят на оценки пользователя (кроме исключения уже
оценённого) и служат нижней планкой в `evaluate`: модель должна обыгрывать
`popularity` и `random`, иначе её ценность сомнительна.
"""
from __future__ import annotations

import random

import numpy as np
import pandas as pd


def _seen_by_user(train: pd.DataFrame) -> dict[int, set[int]]:
    """user_id -> множество оценённых item_id (нативные int)."""
    seen: dict[int, set[int]] = {}
    for user, item in zip(
        train["user_id"].to_numpy().tolist(),
        train["item_id"].to_numpy().tolist(),
        strict=True,
    ):
        seen.setdefault(user, set()).add(item)
    return seen


class PopularityRecommender:
    """Top-k айтемов по байесовской средней оценке, одинаково для всех.

    Рейтинг айтема: ``(sum + C * global_mean) / (count + C)`` с C =
    ``prior_weight`` (байесовская средняя / shrinkage к глобальному среднему).
    Айтем с единственной оценкой не обгоняет стабильно оценённый айтем
    со схожим средним; при ``prior_weight=0`` это просто средняя оценка.

    Порядок детерминирован: по убыванию рейтинга, при равенстве — по
    возрастанию item_id. Пул кандидатов — айтемы, встретившиеся в train
    (у остальных нет рейтинга).
    """

    name = "popularity"

    def __init__(self, prior_weight: float = 10.0) -> None:
        if prior_weight < 0:
            raise ValueError("prior_weight must be >= 0")
        self.prior_weight = prior_weight
        self._ranked: list[tuple[int, float]] = []
        self._seen: dict[int, set[int]] = {}

    def fit(
        self, train: pd.DataFrame, items: pd.DataFrame | None = None
    ) -> PopularityRecommender:
        """Считает рейтинги айтемов и множества оценённого по пользователям."""
        if len(train) == 0:
            self._ranked = []
            self._seen = {}
            return self
        item_arr, inverse = np.unique(
            train["item_id"].to_numpy(), return_inverse=True
        )
        ratings = train["rating"].to_numpy(dtype=np.float64)
        counts = np.bincount(inverse, minlength=len(item_arr)).astype(np.float64)
        sums = np.bincount(inverse, weights=ratings, minlength=len(item_arr))
        global_mean = float(ratings.mean())
        prior = float(self.prior_weight)
        scores = (sums + prior * global_mean) / (counts + prior)
        # item_arr уже возрастает, поэтому lexsort даёт tie-break по item_id.
        order = np.lexsort((item_arr, -scores))
        self._ranked = [
            (int(item_arr[i]), float(scores[i])) for i in order.tolist()
        ]
        self._seen = _seen_by_user(train)
        return self

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        """Top-k айтемов по рейтингу среди неоценённых пользователем.

        Неизвестный пользователь (нет в train) получает общий топ-k —
        холодный старт без данных о нём.
        """
        seen = self._seen.get(int(user_id), set()) if exclude_seen else set()
        result = [
            (item, score) for item, score in self._ranked if item not in seen
        ]
        return result[: max(k, 0)]


class RandomRecommender:
    """Детерминированная случайная выборка из неоценённых айтемов.

    RNG создаётся на каждый вызов с сидом ``f"{seed}:{user_id}"``: при
    одном seed рекомендации воспроизводимы, но различаются по пользователям.
    Score фиктивный (1.0) — порядок задаётся выборкой, не скором.
    """

    name = "random"

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self._universe: list[int] = []
        self._seen: dict[int, set[int]] = {}

    def fit(
        self, train: pd.DataFrame, items: pd.DataFrame | None = None
    ) -> RandomRecommender:
        """Запоминает пул айтемов train и оценённое по пользователям."""
        self._universe = [
            int(item) for item in np.unique(train["item_id"].to_numpy())
        ]
        self._seen = _seen_by_user(train)
        return self

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        """До k случайных неоценённых айтемов (воспроизводимо по seed)."""
        if k <= 0 or not self._universe:
            return []
        seen = self._seen.get(int(user_id), set()) if exclude_seen else set()
        pool = [item for item in self._universe if item not in seen]
        if not pool:
            return []
        rng = random.Random(f"{self.seed}:{int(user_id)}")
        picks = rng.sample(pool, min(k, len(pool)))
        return [(item, 1.0) for item in picks]
