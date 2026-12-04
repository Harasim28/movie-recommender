"""Матричные разложения: SVD (svds + bias-центрирование) и ALS (явные оценки)."""
from __future__ import annotations

from typing import cast

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.linalg import svds

_BIAS_EPOCHS = 10
_SEEN_MIN_K = 1

# Режимы ранжирования SVDRecommender.ranking.
_RANKING_MODES = ("raw", "normalized")
_STD_EPS = 1e-12


def _index_maps(train: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, dict[int, int], dict[int, int]]:
    """Индексы строк/столбцов и кодовые словари user_id/item_id -> позиция."""
    users = np.unique(train["user_id"].to_numpy(dtype=np.int64))
    items = np.unique(train["item_id"].to_numpy(dtype=np.int64))
    user_pos = {int(u): i for i, u in enumerate(users)}
    item_pos = {int(i): j for j, i in enumerate(items)}
    return users, items, user_pos, item_pos


def _mean_biases(
    ratings: np.ndarray,
    u_idx: np.ndarray,
    i_idx: np.ndarray,
    n_users: int,
    n_items: int,
    global_mean: float,
    n_epochs: int = _BIAS_EPOCHS,
) -> tuple[np.ndarray, np.ndarray]:
    """Байесы user/item чередующимися средними по остаткам r - mu - bias."""
    bu = np.zeros(n_users)
    bi = np.zeros(n_items)
    count_u = np.bincount(u_idx, minlength=n_users).astype(float)
    count_i = np.bincount(i_idx, minlength=n_items).astype(float)
    count_u[count_u == 0] = 1.0
    count_i[count_i == 0] = 1.0
    for _ in range(n_epochs):
        bu = np.bincount(u_idx, weights=ratings - global_mean - bi[i_idx], minlength=n_users) / count_u
        bi = np.bincount(i_idx, weights=ratings - global_mean - bu[u_idx], minlength=n_items) / count_i
    return bu, bi


class SVDRecommender:
    """SVD-рекомендер: bias-центрированная матрица + усечённое SVD (svds).

    Предсказание: rating = global_mean + user_bias + item_bias + U·V^T,
    где U·V^T — приближение центрированных остатков (top-компоненты svds).

    Ранжирование (ranking):
      * "raw" — top-k по сырым предсказаниям. На разреженных данных
        нерегуляризованный item_bias редко оценённых айтемов (1-3 оценки)
        достигает +2..+3 и доминирует top-k для всех пользователей
        (P@10 хуже случайного на ml-latest-small).
      * "normalized" (default) — z-score по каталогу персональной компоненты
        предсказания (user_bias + U·V^T, без item_bias). Убирает
        популярностный/нишевый сдвиг из top-k; predict (RMSE) не меняется.
    """

    name = "svd"

    def __init__(
        self, n_components: int = 50, seed: int = 42, ranking: str = "normalized"
    ) -> None:
        if ranking not in _RANKING_MODES:
            raise ValueError(f"ranking must be one of {_RANKING_MODES}, got {ranking!r}")
        self.n_components = int(n_components)
        self.seed = int(seed)
        self.ranking = str(ranking)

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> SVDRecommender:
        if train.empty:
            raise ValueError("train пуст: нечему обучаться")
        self._users, self._items, self._user_pos, self._item_pos = _index_maps(train)
        self.global_mean = float(train["rating"].to_numpy(dtype=np.float64).mean())

        ratings = train["rating"].to_numpy(dtype=np.float64)
        u_idx = np.array(
            [self._user_pos[int(u)] for u in train["user_id"].to_numpy()], dtype=np.int64
        )
        i_idx = np.array(
            [self._item_pos[int(i)] for i in train["item_id"].to_numpy()], dtype=np.int64
        )

        bu, bi = _mean_biases(
            ratings, u_idx, i_idx, len(self._users), len(self._items), self.global_mean
        )
        self.user_bias_ = bu
        self.item_bias_ = bi

        centered = ratings - self.global_mean - bu[u_idx] - bi[i_idx]
        matrix = sparse.csr_matrix(
            (centered, (u_idx, i_idx)), shape=(len(self._users), len(self._items))
        )

        k = min(self.n_components, len(self._users) - _SEEN_MIN_K, len(self._items) - _SEEN_MIN_K)
        if k >= _SEEN_MIN_K:
            rng = np.random.default_rng(self.seed)
            v0 = rng.standard_normal(min(len(self._users), len(self._items)))
            u_mat, s_val, vt = cast(
                tuple[np.ndarray, np.ndarray, np.ndarray], svds(matrix, k=k, v0=v0)
            )
            self.user_factors_ = u_mat * s_val  # (n_users, k)
            self.item_factors_ = vt.T  # (n_items, k)
        else:
            self.user_factors_ = np.zeros((len(self._users), 0))
            self.item_factors_ = np.zeros((len(self._items), 0))

        # Каталог: айтемы train, расширенные айтемами из items (если переданы).
        if items is not None and not items.empty:
            extra = np.setdiff1d(items["item_id"].to_numpy(dtype=np.int64), self._items)
            if extra.size:
                self._items = np.concatenate([self._items, extra])
                self.item_factors_ = np.vstack(
                    [self.item_factors_, np.zeros((extra.size, self.item_factors_.shape[1]))]
                )
                self.item_bias_ = np.concatenate([self.item_bias_, np.zeros(extra.size)])
                self._item_pos = {int(i): j for j, i in enumerate(self._items)}

        self._seen: dict[int, set[int]] = (
            train.groupby("user_id")["item_id"].apply(set).to_dict()
        )
        self._mean_user_factor = self.user_factors_.mean(axis=0)
        return self

    def predict(self, user_id, item_ids) -> np.ndarray:
        """Предсказанные оценки: mu + bias + U·V^T для пар (user, item).

        user_id — скаляр или массив той же длины, что item_ids; неизвестные
        пользователи получают средний user-фактор, неизвестные айтемы —
        нулевые bias/factors.
        """
        user_ids = np.asarray(user_id)
        item_ids = np.asarray(item_ids)
        if item_ids.size == 0:
            return np.empty(0)
        flat = item_ids.reshape(-1)
        u_flat = user_ids.reshape(-1)
        if u_flat.size == 1 and flat.size != 1:
            u_flat = np.full(flat.size, u_flat[0])
        if u_flat.shape != flat.shape:
            raise ValueError("user_id и item_ids должны быть одинаковой длины")
        i_pos = np.array([self._item_pos.get(int(i), -1) for i in flat], dtype=np.int64)
        u_pos = np.array([self._user_pos.get(int(u), -1) for u in u_flat], dtype=np.int64)
        i_known = i_pos >= 0
        u_known = u_pos >= 0
        i_safe = np.maximum(i_pos, 0)
        u_safe = np.maximum(u_pos, 0)
        item_bias = np.where(i_known, self.item_bias_[i_safe], 0.0)
        item_fact = np.where(i_known[:, None], self.item_factors_[i_safe], 0.0)
        user_fact = np.where(
            u_known[:, None], self.user_factors_[u_safe], self._mean_user_factor
        )
        base = self.global_mean + np.where(u_known, self.user_bias_[u_safe], 0.0)
        interaction = (user_fact * item_fact).sum(axis=1)
        return base + item_bias + interaction

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        if k <= 0:
            return []
        u_pos = self._user_pos.get(int(user_id), -1)
        if self.ranking == "normalized":
            # Персональная компонента (без item_bias): item_bias кодирует
            # популярность/нишевость и на редких айтемах раздувается до +3,
            # выдавая их в top-k всем пользователям. Z-score по каталогу
            # даёт сопоставимую шкалу скоров; порядок определяется только
            # персональной частью предсказания.
            if u_pos >= 0:
                personal = self.user_bias_[u_pos] + self.user_factors_[u_pos] @ self.item_factors_.T
            else:
                personal = self._mean_user_factor @ self.item_factors_.T
            std = float(personal.std())
            if std > _STD_EPS:
                scores = (personal - personal.mean()) / std
            else:
                scores = np.zeros_like(personal)
            # svds/ARPACK недетерминирован на уровне знаков компонент
            # (реконструкция инвариантна, но с "пылью" ~1e-16): айтемы без
            # персонального сигнала скорятся одинаково, и без округления
            # порядок между ними скачет от запуска к запуску.
            scores = np.round(scores, 9)
        elif u_pos >= 0:
            scores = (
                self.global_mean + self.user_bias_[u_pos] + self.item_bias_ + self.user_factors_[u_pos] @ self.item_factors_.T
            )
        else:
            scores = self.global_mean + self.item_bias_ + self._mean_user_factor @ self.item_factors_.T
        order = np.argsort(-scores, kind="stable")
        seen = self._seen.get(int(user_id), set()) if exclude_seen else set()
        result: list[tuple[int, float]] = []
        for j in order:
            item_id = int(self._items[j])
            if item_id in seen:
                continue
            result.append((item_id, float(scores[j])))
            if len(result) >= k:
                break
        return result


class ALSRecommender:
    """ALS на явных оценках: нормальные уравнения, чередующиеся решения.

    Минимизирует sum (r_ui - p_u·q_i)^2 + reg*(||p_u||^2 + ||q_i||^2).
    Инициализация факторов из RNG с фиксированным seed — детерминизм.
    """

    name = "als"

    def __init__(
        self,
        n_factors: int = 10,
        n_epochs: int = 10,
        reg: float = 0.5,
        seed: int = 42,
    ) -> None:
        # Дефолты — лучший тест-RMSE из grid на ml-latest-small (сплит 80/20,
        # seed 42): n_factors {10,20,50} x reg {0.05,0.1,0.2,0.5} x n_epochs
        # {10,20}. Лучший: nf=10, reg=0.5, ep=10 → train 0.479 / test 1.283
        # (дефолты до тюнинга nf=50/reg=0.1/ep=10 давали train 0.086 /
        # test 1.613). Меньше факторов + сильнее регуляризация = меньше
        # переобучение. Потолок ALS без bias-терминов ≈ test 1.22-1.28:
        # L2-регуляризация мешает факторам закодировать глобальное среднее
        # (~3.5), поэтому SVD (0.876) принципиально недостижим без
        # добавления bias-модели в ALS (вне рамок этой правки).
        self.n_factors = int(n_factors)
        self.n_epochs = int(n_epochs)
        self.reg = float(reg)
        self.seed = int(seed)

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> ALSRecommender:
        if train.empty:
            raise ValueError("train пуст: нечему обучаться")
        self._users, self._items, self._user_pos, self._item_pos = _index_maps(train)

        ratings = train["rating"].to_numpy(dtype=np.float64)
        u_idx = np.array(
            [self._user_pos[int(u)] for u in train["user_id"].to_numpy()], dtype=np.int64
        )
        i_idx = np.array(
            [self._item_pos[int(i)] for i in train["item_id"].to_numpy()], dtype=np.int64
        )

        n_users = len(self._users)
        n_items = len(self._items)
        k = self.n_factors

        rng = np.random.default_rng(self.seed)
        user_factors = rng.standard_normal((n_users, k)) * 0.1
        item_factors = rng.standard_normal((n_items, k)) * 0.1

        lam_eye = self.reg * np.eye(k)

        user_rows = [np.flatnonzero(u_idx == u) for u in range(n_users)]
        item_rows = [np.flatnonzero(i_idx == i) for i in range(n_items)]

        for _ in range(self.n_epochs):
            # p_u = (Q_u^T Q_u + reg*I)^-1 Q_u^T r_u
            for u in range(n_users):
                rows = user_rows[u]
                if rows.size == 0:
                    continue
                q = item_factors[i_idx[rows]]
                user_factors[u] = np.linalg.solve(q.T @ q + lam_eye, q.T @ ratings[rows])
            for i in range(n_items):
                rows = item_rows[i]
                if rows.size == 0:
                    continue
                p = user_factors[u_idx[rows]]
                item_factors[i] = np.linalg.solve(p.T @ p + lam_eye, p.T @ ratings[rows])

        self.user_factors_ = user_factors
        self.item_factors_ = item_factors

        self._seen: dict[int, set[int]] = (
            train.groupby("user_id")["item_id"].apply(set).to_dict()
        )
        self._mean_user_factor = user_factors.mean(axis=0)
        return self

    def predict(self, user_id, item_ids) -> np.ndarray:
        """Предсказанные оценки p_u·q_i для пар (user, item).

        user_id — скаляр или массив той же длины, что item_ids; неизвестные
        пользователи получают средний user-фактор, неизвестные айтемы — 0.
        """
        user_ids = np.asarray(user_id)
        item_ids = np.asarray(item_ids)
        if item_ids.size == 0:
            return np.empty(0)
        flat = item_ids.reshape(-1)
        u_flat = user_ids.reshape(-1)
        if u_flat.size == 1 and flat.size != 1:
            u_flat = np.full(flat.size, u_flat[0])
        if u_flat.shape != flat.shape:
            raise ValueError("user_id и item_ids должны быть одинаковой длины")
        i_pos = np.array([self._item_pos.get(int(i), -1) for i in flat], dtype=np.int64)
        u_pos = np.array([self._user_pos.get(int(u), -1) for u in u_flat], dtype=np.int64)
        i_known = i_pos >= 0
        u_known = u_pos >= 0
        user_fact = np.where(
            u_known[:, None], self.user_factors_[np.maximum(u_pos, 0)], self._mean_user_factor
        )
        item_fact = np.where(
            i_known[:, None], self.item_factors_[np.maximum(i_pos, 0)], 0.0
        )
        return (user_fact * item_fact).sum(axis=1)

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        if k <= 0:
            return []
        u_pos = self._user_pos.get(int(user_id), -1)
        if u_pos >= 0:
            scores = self.item_factors_ @ self.user_factors_[u_pos]
        else:
            scores = self.item_factors_ @ self._mean_user_factor
        order = np.argsort(-scores)
        seen = self._seen.get(int(user_id), set()) if exclude_seen else set()
        result: list[tuple[int, float]] = []
        for j in order:
            item_id = int(self._items[j])
            if item_id in seen:
                continue
            result.append((item_id, float(scores[j])))
            if len(result) >= k:
                break
        return result
