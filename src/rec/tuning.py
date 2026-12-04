"""Grid-поиск весов гибрида по решётке симплекса (P@k / R@k).

Запуск: ``python -m src.rec.tuning --data-dir data/ml-latest-small --k 10``.

Компоненты гибрида обучаются ровно один раз; каждая комбинация весов
оценивается через ``HybridRecommender.set_weights`` без переобучения.
"""
from __future__ import annotations

import argparse
import time
from itertools import combinations
from math import comb

import pandas as pd

from .base import Recommender
from .data import load_items, load_ratings, train_test_split_ratings
from .hybrid import HybridRecommender
from .metrics import ranking_eval

#: Верхняя граница числа комбинаций на перебор (66 = решётка 3 компонент с шагом 0.1).
MAX_COMBINATIONS = 66

#: Дефолты как в cli.py (одинаковое написание пути/параметров).
DEFAULT_DATA_DIR = "data/ml-latest-small"
DEFAULT_K = 10


def _weight_grid(
    names: list[str], step: float = 0.1, max_combinations: int = MAX_COMBINATIONS
) -> list[dict[str, float]]:
    """Все наборы весов на целочисленной решётке симплекса с суммой 1.

    Веса кратны ``step``; если решётка превышает ``max_combinations``,
    шаг автоматически грубеет (n = 1/step уменьшается до влезания в лимит).
    """
    n = round(1.0 / step)
    if step <= 0 or step > 1 or n < 1:
        raise ValueError(f"step должен быть в (0, 1], получено {step}")
    m = len(names)
    if m < 1:
        raise ValueError("нужна хотя бы одна компонента")
    while n > 1 and comb(n + m - 1, m - 1) > max_combinations:
        n -= 1
    grid: list[dict[str, float]] = []
    # решётка {v_i >= 0, sum v_i = n} в лексикографическом порядке
    for combo in combinations(range(n + m - 1), m - 1):
        # v_i = смещение минус позиция → неотрицательные части, сумма n
        parts = [combo[0]]
        for pos in range(1, m - 1):
            parts.append(combo[pos] - combo[pos - 1] - 1)
        parts.append(n + m - 2 - combo[-1])
        grid.append(
            {name: count / n for name, count in zip(names, parts, strict=True)}
        )
    return grid


def grid_search_weights(
    train: pd.DataFrame,
    test: pd.DataFrame,
    items: pd.DataFrame | None = None,
    k: int = 10,
    threshold: float = 4.0,
    step: float = 0.1,
    components: dict[str, Recommender] | None = None,
) -> list[dict]:
    """Перебирает веса гибрида по решётке симплекса, оценивая P@k и R@k.

    Компоненты обучаются один раз (веса стартовой точки — первый узел
    решётки), дальше каждая комбинация переключается через
    ``HybridRecommender.set_weights`` — без повторного ``fit``.

    Args:
        train: train-сплит оценок (колонки как в rec.data.COLS).
        test: test-сплит; relevant = айтемы с rating >= threshold.
        items: айтемы (item_id, title, genres) для контентной компоненты.
        k: длина рекомендаций для метрик.
        threshold: граница relevant-рейтинга в test.
        step: шаг решётки весов (грубеет при превышении лимита комбинаций).
        components: готовые необученные компоненты; None → дефолтный набор
            item_cf + svd + content.

    Returns:
        Список ``{weights, precision, recall}``, отсортированный по
        убыванию precision, при равенстве — по убыванию recall, затем
        детерминированно по самим весам.
    """
    if components is None:
        components = HybridRecommender._default_components()
    if not components:
        raise ValueError("нужна хотя бы одна компонента")
    names = list(components)
    grid = _weight_grid(names, step=step)
    model = HybridRecommender(components=components, weights=grid[0])
    model.fit(train, items)
    results: list[dict] = []
    for weights in grid:
        model.set_weights(weights)
        metrics = ranking_eval(model, train, test, k=k, threshold=threshold)
        results.append(
            {
                "weights": dict(weights),
                "precision": metrics[f"precision@{k}"],
                "recall": metrics[f"recall@{k}"],
            }
        )
    results.sort(
        key=lambda row: (
            -row["precision"],
            -row["recall"],
            tuple(row["weights"][name] for name in names),
        )
    )
    return results


def main(argv: list[str] | None = None) -> int:
    """CLI: грузит ml-latest-small, гоняет grid-поиск, печатает топ и лучшие веса."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    parser.add_argument("--k", type=int, default=DEFAULT_K)
    parser.add_argument("--threshold", type=float, default=4.0)
    parser.add_argument("--step", type=float, default=0.1)
    parser.add_argument("--top", type=int, default=15, help="сколько лучших строк напечатать")
    args = parser.parse_args(argv)

    ratings = load_ratings(args.data_dir)
    items = load_items(args.data_dir)
    train, test = train_test_split_ratings(ratings)
    print(
        f"сплит ml-latest-small: train {len(train)} / test {len(test)} строк, "
        f"threshold={args.threshold}, k={args.k}"
    )

    start = time.perf_counter()
    results = grid_search_weights(
        train, test, items, k=args.k, threshold=args.threshold, step=args.step
    )
    elapsed = time.perf_counter() - start

    print(f"комбинаций: {len(results)}; перебор {elapsed:.1f} с")
    header = f"{'weights':<48} {'P@' + str(args.k):>8} {'R@' + str(args.k):>8}"
    print(header)
    for row in results[: max(args.top, 0)]:
        weights = ", ".join(f"{name}={w:.1f}" for name, w in row["weights"].items())
        print(f"{weights:<48} {row['precision']:>8.4f} {row['recall']:>8.4f}")
    best = results[0]
    print(
        f"лучшие веса: {best['weights']} "
        f"P@{args.k}={best['precision']:.4f} R@{args.k}={best['recall']:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
