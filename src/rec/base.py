"""Общий контракт рекомендательных моделей.

Параллельная волна (cf/mf/content/hybrid) должна импортировать `Recommender`
отсюда, чтобы её модели проходили как тип для `ranking_eval`.
"""
from typing import Protocol

import pandas as pd


class Recommender(Protocol):
    """Минимальный интерфейс рекомендера.

    Attributes:
        name: человекочитаемое имя модели (для логов/сравнения рунов).
    """

    name: str

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> "Recommender":
        """Обучает модель на train (колонки как в `rec.data.COLS`).

        Args:
            train: DataFrame с колонками user_id, item_id, rating, timestamp.
            items: необязательные айтемы (item_id, title, genres) для
                контентных/гибридных моделей.

        Returns:
            Self после обучения.
        """
        ...

    def recommend(self, user_id: int, k: int = 10, exclude_seen: bool = True) -> list[tuple[int, float]]:
        """Возвращает до k рекомендаций [(item_id, score), ...] по убыванию score."""
        ...
