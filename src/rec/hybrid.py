"""Гибрид: взвешенная смесь скоров компонентных моделей поверх min-max нормализации."""
import numpy as np
import pandas as pd

from rec.base import Recommender

#: Веса дефолтного набора компонент (item_cf + svd + content).
DEFAULT_HYBRID_WEIGHTS: dict[str, float] = {"item_cf": 0.4, "svd": 0.4, "content": 0.2}


class HybridRecommender:
    """Линейная смесь нескольких рекомендеров.

    Кандидатов дают сами компоненты (каждая вызывается с тем же k); скоры
    каждой компоненты min-max нормализуются по её собственному списку
    (равные скоры → 0, как у sklearn MinMaxScaler), айтем вне списка
    компоненты получает от неё вклад 0 (ниже её худшего кандидата).
    Итог — взвешенная сумма, top-k, exclude_seen гарантируется самим
    гибридом по train даже если компонента игнорирует флаг.

    Attributes:
        name: имя модели для логов/сравнения рунов.
    """

    name = "hybrid"

    def __init__(
        self,
        components: dict[str, Recommender] | None = None,
        weights: dict[str, float] | None = None,
    ) -> None:
        self._components: dict[str, Recommender] | None = (
            dict(components) if components is not None else None
        )
        self._weights: dict[str, float] | None = dict(weights) if weights is not None else None
        self._seen: dict[int, set[int]] = {}
        self._fitted = False

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> "HybridRecommender":
        """Обучает все компоненты (items пробрасывается каждой из них)."""
        components = self._components
        if components is None:
            components = self._default_components()
            self._components = components
            if self._weights is None:
                self._weights = dict(DEFAULT_HYBRID_WEIGHTS)
        if not components:
            raise ValueError("HybridRecommender требует хотя бы одну компоненту")
        weights = self._weights
        if weights is None:  # компоненты заданы явно, веса нет → равные
            weights = {name: 1.0 / len(components) for name in components}
            self._weights = weights
        unknown = set(weights) - set(components)
        if unknown:
            raise ValueError(f"веса без компонент: {sorted(unknown)}")
        if any(w < 0 for w in weights.values()):
            raise ValueError("веса компонент должны быть неотрицательными")

        user_col = train["user_id"].to_numpy(dtype=np.int64)
        item_col = train["item_id"].to_numpy(dtype=np.int64)
        self._seen = {}
        for uid in np.unique(user_col):
            rows = np.flatnonzero(user_col == uid)
            self._seen[int(uid)] = {int(i) for i in item_col[rows]}
        for component in components.values():
            component.fit(train, items)
        self._fitted = True
        return self

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        """Топ-k айтемов по взвешенной сумме нормализованных скоров компонент."""
        if not self._fitted:
            raise RuntimeError("HybridRecommender.fit() не вызван")
        components = self._components
        weights = self._weights
        if components is None or weights is None:
            raise RuntimeError("HybridRecommender.fit() не вызван")
        if k <= 0:
            return []
        uid = int(user_id)
        merged: dict[int, float] = {}
        for name, component in components.items():
            weight = weights.get(name, 0.0)
            if weight == 0.0:  # нулевой вклад — компоненту не спрашиваем
                continue
            recs = component.recommend(uid, k, exclude_seen)
            if not recs:
                continue
            scores = np.asarray([score for _item, score in recs], dtype=float)
            lo, hi = float(scores.min()), float(scores.max())
            span = hi - lo
            normalized = (scores - lo) / span if span > 1e-12 else np.zeros_like(scores)
            for (item, _score), norm_score in zip(recs, normalized, strict=True):
                merged[int(item)] = merged.get(int(item), 0.0) + weight * float(norm_score)
        if exclude_seen:
            for item in self._seen.get(uid, set()):
                merged.pop(item, None)
        ranked = sorted(merged.items(), key=lambda pair: (-pair[1], pair[0]))
        return [(int(item), float(score)) for item, score in ranked[:k]]

    @staticmethod
    def _default_components() -> dict[str, Recommender]:
        """Ленивая сборка дефолтного набора: item_cf + svd + content."""
        try:
            from rec.cf import ItemCFRecommender
            from rec.content import ContentBasedRecommender
            from rec.mf import SVDRecommender
        except ImportError as err:
            raise ImportError(
                "дефолтные компоненты гибрида недоступны "
                "(нужны rec.cf.ItemCFRecommender, rec.mf.SVDRecommender, "
                "rec.content.ContentBasedRecommender); передайте components явно"
            ) from err
        return {
            "item_cf": ItemCFRecommender(),
            "svd": SVDRecommender(),
            "content": ContentBasedRecommender(),
        }
