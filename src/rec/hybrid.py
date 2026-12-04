"""Гибрид: взвешенная смесь скоров компонентных моделей поверх min-max нормализации."""
import numpy as np
import pandas as pd

from .base import Recommender

#: Веса дефолтного набора компонент (item_cf + svd + content).
#:
#: Подобрано grid-поиском решётки симплекса (rec.tuning, шаг 0.1, 66 комбинаций)
#: на ml-latest-small: сплит 80/20 (seed 42), k=10, threshold=4.0, ~106 с перебора.
#: Лучшие {item_cf 0.3, svd 0.7, content 0.0} → P@10 0.0759 / R@10 0.0753
#: против одиночного item_cf 0.0568 / 0.0651 (+34% P@10) и svd 0.0603 / 0.0495;
#: старые равные 0.4/0.4/0.2 давали 0.0264 / 0.0294. Content (P@10 0.0035)
#: при любом ненулевом весе только ухудшает смесь → 0.0. Зависит от top-N-нормализации
#: скоров SVD (rec.mf): без неё svd (P@10 0.0003) тянет гибрид вниз.
DEFAULT_HYBRID_WEIGHTS: dict[str, float] = {"item_cf": 0.3, "svd": 0.7, "content": 0.0}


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

    def set_weights(self, weights: dict[str, float]) -> "HybridRecommender":
        """Заменяет веса компонент обученного гибрида без переобучения.

        Для grid-поиска весов (rec.tuning): компоненты остаются обученными,
        меняется только смешивание. Валидация как в fit(). Компоненты без
        веса в ``weights`` дают нулевой вклад (recommend читает через get).
        """
        if not self._fitted or self._components is None:
            raise RuntimeError("HybridRecommender.fit() не вызван")
        unknown = set(weights) - set(self._components)
        if unknown:
            raise ValueError(f"веса без компонент: {sorted(unknown)}")
        if any(w < 0 for w in weights.values()):
            raise ValueError("веса компонент должны быть неотрицательными")
        self._weights = dict(weights)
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
            from .cf import ItemCFRecommender
            from .content import ContentBasedRecommender
            from .mf import SVDRecommender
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
