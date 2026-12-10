"""Контентная модель: TF-IDF профили по жанрам (+ год) и косинусная близость."""
import math
import re
from collections import Counter

import numpy as np
import pandas as pd

_YEAR_RE = re.compile(r"\((\d{4})\)\s*$")


def _genre_list(value: object) -> list[str]:
    """Жанры одной записи items: split по '|' с пропуском NaN/пустых."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    return [g for g in str(value).split("|") if g]


def _title_year(title: object) -> int | None:
    """Год из конца title вида 'Movie Title (1995)'."""
    if title is None or (isinstance(title, float) and pd.isna(title)):
        return None
    match = _YEAR_RE.search(str(title))
    return int(match.group(1)) if match else None


class ContentBasedRecommender:
    """Рекомендации по контенту айтемов.

    Профиль фильма — multi-hot TF-IDF по жанрам (tf=1 у присутствующих жанров,
    smooth idf, L2-нормировка), опционально дополненный координатой года из
    title, отмасштабированной в [0, 1] по каталогу. Профиль пользователя —
    среднее профилей фильмов из train, взвешенное их rating. Рекомендации —
    косинусная близость профиля пользователя к профилям фильмов каталога.

    Attributes:
        name: имя модели для логов/сравнения рунов.
    """

    name = "content"

    def __init__(self, max_features: int | None = None, use_year: bool = True) -> None:
        if max_features is not None and max_features <= 0:
            raise ValueError(f"max_features должен быть положительным, got {max_features}")
        self._max_features = max_features
        self._use_year = use_year
        self._item_ids: np.ndarray = np.array([], dtype=np.int64)
        self._profiles: np.ndarray = np.zeros((0, 0), dtype=float)
        self._user_profiles: dict[int, np.ndarray] = {}
        self._seen: dict[int, set[int]] = {}
        self._row_of: dict[int, int] = {}

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> "ContentBasedRecommender":
        """Строит профили фильмов из items и профили пользователей из train."""
        if items is None or len(items) == 0:
            raise ValueError("ContentBasedRecommender.fit требует items (item_id, title, genres)")

        item_ids = np.asarray(items["item_id"].tolist(), dtype=np.int64)
        genre_lists = [_genre_list(g) for g in items["genres"].tolist()]

        # Словарь жанров: топ-max_features по document frequency, ties по алфавиту.
        doc_freq: Counter[str] = Counter()
        for genres in genre_lists:
            doc_freq.update(set(genres))
        vocab = sorted(doc_freq, key=lambda g: (-doc_freq[g], g))
        if self._max_features is not None:
            vocab = vocab[: self._max_features]
        genre_index = {genre: i for i, genre in enumerate(vocab)}

        # Multi-hot TF-IDF: tf=1 → tfidf = idf (smooth: ln((1+N)/(1+df)) + 1).
        n_items = len(item_ids)
        idf = np.array(
            [math.log((1 + n_items) / (1 + doc_freq[genre])) + 1 for genre in vocab],
            dtype=float,
        )
        profiles = np.zeros((n_items, len(vocab)), dtype=float)
        for row, genres in enumerate(genre_lists):
            for genre in set(genres):
                col = genre_index.get(genre)
                if col is not None:
                    profiles[row, col] = idf[col]

        # Опциональная координата года: [0, 1] по каталогу, NaN-год → медиана.
        years = [_title_year(t) for t in items["title"].tolist()]
        available = [y for y in years if y is not None]
        if self._use_year and available:
            fill = float(np.median(available))
            y_min, y_max = float(min(available)), float(max(available))
            span = y_max - y_min
            year_col = np.zeros(n_items, dtype=float)
            for row, year in enumerate(years):
                value = fill if year is None else float(year)
                year_col[row] = (value - y_min) / span if span > 0 else 0.0
            profiles = np.hstack([profiles, year_col.reshape(-1, 1)])

        # L2-нормировка строк: нулевые профили (жанров нет) остаются нулями.
        norms = np.linalg.norm(profiles, axis=1, keepdims=True)
        profiles = np.divide(profiles, norms, out=np.zeros_like(profiles), where=norms > 0)

        self._item_ids = item_ids
        self._profiles = profiles

        # Профиль пользователя: среднее профилей просмотренных, взвешенное rating.
        row_of = {int(item_id): row for row, item_id in enumerate(item_ids)}
        self._row_of = row_of
        dim = profiles.shape[1]
        user_col = train["user_id"].to_numpy(dtype=np.int64)
        item_col = train["item_id"].to_numpy(dtype=np.int64)
        rating_col = train["rating"].to_numpy(dtype=float)
        self._seen = {}
        self._user_profiles = {}
        for uid in np.unique(user_col):
            rows = np.flatnonzero(user_col == uid)
            self._seen[int(uid)] = {int(i) for i in item_col[rows]}
            profile = np.zeros(dim, dtype=float)
            weight_sum = 0.0
            for r in rows:
                row = row_of.get(int(item_col[r]))
                if row is None:
                    continue  # фильм вне каталога items — профиля нет
                profile += rating_col[r] * profiles[row]
                weight_sum += rating_col[r]
            if weight_sum > 0:
                self._user_profiles[int(uid)] = profile / weight_sum
        return self

    def similar_items(
        self,
        item_ids: list[int],
        k: int = 10,
        exclude_item_ids: list[int] | None = None,
        allowed_item_ids: list[int] | None = None,
    ) -> list[tuple[int, float]]:
        """Топ-k фильмов, близких к заданным (профиль вкусов без пользователя).

        Профиль — среднее L2-нормированных профилей указанных айтемов; неизвестные
        id игнорируются. Сами указанные айтемы из выдачи исключаются (они «уже
        просмотрены»), плюс `exclude_item_ids`. Сортировка: скор по убыванию,
        при равенстве — item_id по возрастанию.
        """
        if k <= 0 or self._profiles.size == 0:
            return []
        known = [int(i) for i in item_ids if int(i) in self._row_of]
        if not known:
            return []
        rows = [self._row_of[i] for i in known]
        profile = self._profiles[rows].mean(axis=0)
        norm = float(np.linalg.norm(profile))
        if norm == 0.0:
            return []
        scores = self._profiles @ (profile / norm)

        skip = np.array(sorted({*known, *(int(i) for i in (exclude_item_ids or []))}), dtype=np.int64)
        candidates = np.flatnonzero(~np.isin(self._item_ids, skip))
        if allowed_item_ids:
            allowed = np.asarray(sorted({int(i) for i in allowed_item_ids}), dtype=np.int64)
            candidates = candidates[np.isin(self._item_ids[candidates], allowed)]
        if candidates.size == 0:
            return []
        order = candidates[np.lexsort((self._item_ids[candidates], -scores[candidates]))]
        return [(int(self._item_ids[i]), float(scores[i])) for i in order[:k]]

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        """Топ-k фильмов по косинусной близости к профилю пользователя."""
        if k <= 0 or self._profiles.size == 0:
            return []
        profile = self._user_profiles.get(int(user_id))
        if profile is None:
            return []
        norm = float(np.linalg.norm(profile))
        if norm == 0.0:
            return []
        scores = self._profiles @ (profile / norm)

        candidates = np.arange(len(self._item_ids))
        if exclude_seen:
            seen = self._seen.get(int(user_id), set())
            if seen:
                candidates = candidates[
                    ~np.isin(self._item_ids, np.array(sorted(seen), dtype=np.int64))
                ]
        if candidates.size == 0:
            return []
        # score по убыванию, при равенстве — item_id по возрастанию.
        order = candidates[np.lexsort((self._item_ids[candidates], -scores[candidates]))]
        return [(int(self._item_ids[i]), float(scores[i])) for i in order[:k]]
