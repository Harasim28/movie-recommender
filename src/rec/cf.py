"""Коллаборативная фильтрация: user-user и item-item CF на разреженных матрицах.

Обе модели строят матрицу user×item (scipy.sparse) и считают близость по
оценкам, центрированным на среднее пользователя. У ItemCF это adjusted
cosine (Sarwar et al., 2001): центрирование по пользователям устраняет
разброс их шкал. Близости айтемов считаются только для co-rated пар —
как ненулевые элементы разреженного произведения ``C.T @ C``, без полного
O(n^2) перебора всех пар.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import sparse


def _build_matrix(
    train: pd.DataFrame,
) -> tuple[sparse.csr_matrix, np.ndarray, np.ndarray]:
    """Разреженная матрица user×item и отображения id -> позиция."""
    users, user_pos = np.unique(train["user_id"].to_numpy(), return_inverse=True)
    items, item_pos = np.unique(train["item_id"].to_numpy(), return_inverse=True)
    mat = sparse.csr_matrix(
        (
            train["rating"].to_numpy(dtype=np.float64),
            (user_pos, item_pos),
        ),
        shape=(len(users), len(items)),
    )
    return mat, users, items


def _center_rows(mat: sparse.csr_matrix) -> tuple[sparse.csr_matrix, np.ndarray]:
    """Вычитает среднее строки (пользователя) из каждой ненулевой оценки.

    Оценка, равная среднему, остаётся в матрице явным нулём: на скалярные
    произведения это не влияет, но позиция сохраняется для масок.
    """
    counts = np.diff(mat.indptr)
    row_sums = np.asarray(mat.sum(axis=1)).ravel()
    means = np.divide(
        row_sums, counts, out=np.zeros_like(row_sums), where=counts > 0
    )
    centered = mat.copy()
    centered.data = centered.data - np.repeat(means, counts)
    return centered, means


def _row_norms(mat: sparse.csr_matrix) -> np.ndarray:
    """Евклидовы нормы строк разреженной матрицы."""
    return np.sqrt(np.asarray(mat.multiply(mat).sum(axis=1)).ravel())


class UserCFRecommender:
    """User-based CF: прогноз — взвешенное среднее по k ближайшим соседям.

    ``score(u, i) = mean_u + sum_v sim(u, v) * (r_vi - mean_v) / sum_v sim(u, v)``
    по k пользователям с наибольшей положительной косинусной близостью
    центрированных оценок. Близости хранятся плотной матрицей n_users x
    n_users (для ml-latest-small это 610 x 610).
    """

    name = "user_cf"

    def __init__(self, k_neighbors: int = 40, similarity: str = "cosine") -> None:
        if similarity != "cosine":
            raise ValueError(
                f"unknown similarity {similarity!r}; supported: 'cosine'"
            )
        if k_neighbors < 1:
            raise ValueError("k_neighbors must be >= 1")
        self.k_neighbors = k_neighbors
        self.similarity = similarity
        self._mat: sparse.csr_matrix | None = None
        self._centered: sparse.csr_matrix | None = None
        self._means: np.ndarray | None = None
        self._sim: np.ndarray | None = None
        self._user_pos: dict[int, int] = {}
        self._item_ids: np.ndarray = np.array([], dtype=np.int64)

    def fit(
        self, train: pd.DataFrame, items: pd.DataFrame | None = None
    ) -> UserCFRecommender:
        """Учит косинусную близость пользователей по центрированным оценкам."""
        mat, users, item_ids = _build_matrix(train)
        centered, means = _center_rows(mat)
        norms = _row_norms(centered)
        sim = np.asarray((centered @ centered.T).todense(), dtype=np.float64)
        denom = np.maximum(norms[:, None] * norms[None, :], 1e-12)
        sim = sim / denom
        np.fill_diagonal(sim, 0.0)
        self._mat = mat
        self._centered = centered
        self._means = means
        self._sim = sim
        self._user_pos = {int(u): i for i, u in enumerate(users)}
        self._item_ids = item_ids
        return self

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        """Top-k айтемов по прогнозу взвешенного среднего соседей."""
        if self._sim is None or self._mat is None:
            raise RuntimeError("fit must be called before recommend")
        pos = self._user_pos.get(int(user_id))
        if pos is None:
            return []
        sims = self._sim[pos]
        assert self._centered is not None and self._means is not None
        order = np.argsort(-sims, kind="stable")
        top = order[: self.k_neighbors]
        top = top[sims[top] > 0]
        if top.size == 0:
            return []
        weights = sims[top]
        neighbors = self._centered[top]
        num = np.asarray(neighbors.T @ weights).ravel()
        rated_mask = neighbors.copy()
        rated_mask.data = np.ones_like(rated_mask.data)
        den = np.asarray(rated_mask.T @ weights).ravel()
        n_items = self._item_ids.shape[0]
        scores = np.full(n_items, -np.inf)
        has = den > 0
        scores[has] = self._means[pos] + num[has] / den[has]
        if exclude_seen:
            scores[self._mat[pos].indices] = -np.inf
        ranked = np.lexsort((np.arange(n_items), -scores))
        result: list[tuple[int, float]] = []
        for idx in ranked[: max(k, 0)]:
            if not np.isfinite(scores[idx]):
                break
            result.append((int(self._item_ids[idx]), float(scores[idx])))
        return result


def _top_k_neighbors(
    sim: sparse.csr_matrix, k: int
) -> list[list[tuple[int, float]]]:
    """По каждой строке — k соседей с наибольшей положительной близостью.

    Порядок детерминирован: убывание similarity, при равенстве — по
    возрастанию индекса айтема (совпадает с порядком item_id).
    """
    neighbors: list[list[tuple[int, float]]] = []
    shape = sim.shape
    assert shape is not None
    indptr = np.asarray(sim.indptr)
    indices = np.asarray(sim.indices)
    data = np.asarray(sim.data)
    for row in range(shape[0]):
        start, end = indptr[row], indptr[row + 1]
        cols = indices[start:end]
        vals = data[start:end]
        if cols.size > k:
            part = np.argpartition(vals, cols.size - k)[-k:]
            cols, vals = cols[part], vals[part]
        pairs = sorted(
            ((int(c), float(v)) for c, v in zip(cols, vals, strict=True)),
            key=lambda p: (-p[1], p[0]),
        )
        neighbors.append([p for p in pairs if p[1] > 0.0])
    return neighbors


class ItemCFRecommender:
    """Item-based CF (adjusted cosine): близости только по co-rated парам.

    ``score(u, i) = sum_j sim(i, j) * r_uj`` по k ближайшим соседям каждого
    айтема, который оценил пользователь; соседи — айтемы с наибольшей
    положительной косинусной близостью центрированных оценок.
    """

    name = "item_cf"

    def __init__(self, k_neighbors: int = 40) -> None:
        if k_neighbors < 1:
            raise ValueError("k_neighbors must be >= 1")
        self.k_neighbors = k_neighbors
        self._mat: sparse.csr_matrix | None = None
        self._neighbors: list[list[tuple[int, float]]] = []
        self._user_pos: dict[int, int] = {}
        self._item_ids: np.ndarray = np.array([], dtype=np.int64)

    def fit(
        self, train: pd.DataFrame, items: pd.DataFrame | None = None
    ) -> ItemCFRecommender:
        """Учит близости айтемов по co-rated парам (разреженное произведение)."""
        mat, users, item_ids = _build_matrix(train)
        centered, _means = _center_rows(mat)
        # Ненулевые элементы G = C.T @ C — ровно co-rated пары айтемов;
        # полного перебора всех пар не происходит.
        gram = (centered.T @ centered).tocoo()
        norms_sq = np.asarray(centered.power(2).sum(axis=0)).ravel()
        norms = np.sqrt(norms_sq)
        denom = norms[gram.row] * norms[gram.col]
        sim_vals = np.zeros(gram.nnz, dtype=np.float64)
        nonzero = denom > 0
        sim_vals[nonzero] = gram.data[nonzero] / denom[nonzero]
        sim_vals[gram.row == gram.col] = 0.0
        sim = sparse.csr_matrix(
            (sim_vals, (gram.row, gram.col)), shape=gram.shape
        )
        sim.eliminate_zeros()
        self._mat = mat
        self._neighbors = _top_k_neighbors(sim, self.k_neighbors)
        self._user_pos = {int(u): i for i, u in enumerate(users)}
        self._item_ids = item_ids
        return self

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        """Top-k айтемов по сумме similarity * rating по соседям."""
        if self._mat is None:
            raise RuntimeError("fit must be called before recommend")
        pos = self._user_pos.get(int(user_id))
        if pos is None:
            return []
        row = self._mat[pos]
        scores: dict[int, float] = {}
        for col, rating in zip(row.indices.tolist(), row.data.tolist(), strict=True):
            for nb, sim in self._neighbors[col]:
                scores[nb] = scores.get(nb, 0.0) + sim * rating
        if exclude_seen:
            for col in row.indices.tolist():
                scores.pop(col, None)
        ranked = sorted(scores.items(), key=lambda p: (-p[1], p[0]))
        return [
            (int(self._item_ids[i]), s) for i, s in ranked[: max(k, 0)]
        ]
