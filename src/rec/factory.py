"""Фабрика дефолтного гибрида: item_cf + svd + content.

Импорты компонент ленивые (внутри `build_default`), чтобы отсутствие
одного из модулей rec.cf / rec.mf / rec.content не ломало импорт самого
factory — ошибка проявится только при сборке модели.
"""
from __future__ import annotations

import pandas as pd

from rec.base import Recommender


def build_default(
    train: pd.DataFrame,
    items: pd.DataFrame | None = None,
    weights: dict[str, float] | None = None,
) -> Recommender:
    """Собирает и обучает гибрид item_cf + svd + content.

    Args:
        train: оценки с колонками rec.data.COLS.
        items: айтемы (item_id, title, genres) для контентной компоненты;
            None → контентная компонента не обучится (ContentBasedRecommender
            требует items).
        weights: веса компонент; None → дефолт {item_cf: 0.4, svd: 0.4,
            content: 0.2}. Частичные веса допустимы: компоненты без веса
            дают нулевой вклад.

    Returns:
        Обученный Recommender с name == "hybrid".

    Raises:
        ImportError: если недоступен один из модулей компонент.
    """
    from rec.cf import ItemCFRecommender
    from rec.content import ContentBasedRecommender
    from rec.hybrid import DEFAULT_HYBRID_WEIGHTS, HybridRecommender
    from rec.mf import SVDRecommender

    components: dict[str, Recommender] = {
        "item_cf": ItemCFRecommender(),
        "svd": SVDRecommender(),
        "content": ContentBasedRecommender(),
    }
    resolved = dict(DEFAULT_HYBRID_WEIGHTS) if weights is None else dict(weights)
    model = HybridRecommender(components=components, weights=resolved)
    return model.fit(train, items)
