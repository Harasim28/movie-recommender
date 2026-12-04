"""Тесты grid-поиска весов гибрида (rec.tuning) и set_weights (rec.hybrid)."""
import pandas as pd
import pytest

from rec.base import Recommender
from rec.data import COLS
from rec.hybrid import DEFAULT_HYBRID_WEIGHTS, HybridRecommender
from rec.metrics import ranking_eval
from rec.tuning import MAX_COMBINATIONS, _weight_grid, grid_search_weights


def make_ratings(rows: list[tuple[int, int, float, int]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows, columns=COLS)


class StubModel:
    """Заглушка компоненты: фиксированный топ, счётчик вызовов fit."""

    def __init__(self, recs: list[tuple[int, float]], name: str = "stub") -> None:
        self.name = name
        self._recs = list(recs)
        self.fit_calls = 0

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> "StubModel":
        self.fit_calls += 1
        return self

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        return self._recs[:k]


# user 1: train — просмотренные айтемы 10/11; test-relevant — айтемы 1..3
TUNING_TRAIN = make_ratings([(1, 10, 4.0, 0), (1, 11, 5.0, 0)])
TUNING_TEST = make_ratings(
    [(1, 1, 5.0, 0), (1, 2, 4.5, 0), (1, 3, 4.0, 0), (1, 20, 1.0, 0), (1, 21, 1.0, 0)]
)

# «хорошая» компонента советует relevant-айтемы, «плохая» — мусор
GOOD_RECS = [(1, 9.0), (2, 6.0), (3, 3.0)]
BAD_RECS = [(20, 9.0), (21, 6.0), (22, 3.0)]

TWO_STUBS: dict[str, Recommender] = {
    "good": StubModel(GOOD_RECS, "good"),
    "bad": StubModel(BAD_RECS, "bad"),
}


class TestWeightGrid:
    def test_three_components_step_point_one_is_66_nodes(self):
        grid = _weight_grid(["item_cf", "svd", "content"], step=0.1)
        assert len(grid) == 66
        assert len(grid) <= MAX_COMBINATIONS

    def test_weights_sum_to_one_and_are_grid_multiples(self):
        grid = _weight_grid(["a", "b", "c"], step=0.1)
        assert grid  # непусто
        for weights in grid:
            assert sum(weights.values()) == pytest.approx(1.0)
            for value in weights.values():
                assert value >= 0.0
                assert value == pytest.approx(round(value * 10) / 10)

    def test_no_duplicate_nodes(self):
        grid = _weight_grid(["a", "b", "c"], step=0.1)
        keys = {tuple(sorted(w.items())) for w in grid}
        assert len(keys) == len(grid)

    def test_finer_step_coarsens_to_limit(self):
        # step=0.05 давал бы 231 узел — грубеет до решётки в лимит 66
        grid = _weight_grid(["a", "b", "c"], step=0.05)
        assert len(grid) <= MAX_COMBINATIONS
        assert all(sum(w.values()) == pytest.approx(1.0) for w in grid)

    def test_two_components_step_point_one_is_11_nodes(self):
        grid = _weight_grid(["a", "b"], step=0.1)
        assert len(grid) == 11

    def test_invalid_step_raises(self):
        with pytest.raises(ValueError):
            _weight_grid(["a", "b"], step=1.5)


class TestGridSearchWeights:
    def test_expected_combination_count_three_components(self):
        results = grid_search_weights(
            TUNING_TRAIN, TUNING_TEST, items=None, k=10, step=0.1,
            components={k: StubModel(GOOD_RECS if k == "good" else BAD_RECS, k)
                        for k in ("good", "bad", "flat")},
        )
        assert len(results) == 66
        assert all(set(r) == {"weights", "precision", "recall"} for r in results)

    def test_weights_sum_to_one_in_results(self):
        results = grid_search_weights(
            TUNING_TRAIN, TUNING_TEST, items=None, k=10, components=TWO_STUBS
        )
        assert len(results) == 11
        for row in results:
            assert sum(row["weights"].values()) == pytest.approx(1.0)

    def test_components_fitted_once(self):
        good, bad = StubModel(GOOD_RECS, "good"), StubModel(BAD_RECS, "bad")
        grid_search_weights(
            TUNING_TRAIN, TUNING_TEST, items=None, k=10,
            components={"good": good, "bad": bad},
        )
        assert good.fit_calls == 1 and bad.fit_calls == 1

    def test_results_sorted_by_precision_desc(self):
        results = grid_search_weights(
            TUNING_TRAIN, TUNING_TEST, items=None, k=10, components=TWO_STUBS
        )
        precisions = [row["precision"] for row in results]
        assert precisions == sorted(precisions, reverse=True)

    def test_best_not_worse_than_uniform(self):
        results = grid_search_weights(
            TUNING_TRAIN, TUNING_TEST, items=None, k=10, components=TWO_STUBS
        )
        best = results[0]
        uniform_model = HybridRecommender(
            components={"good": StubModel(GOOD_RECS, "good"),
                        "bad": StubModel(BAD_RECS, "bad")},
            weights={"good": 0.5, "bad": 0.5},
        ).fit(TUNING_TRAIN)
        uniform = ranking_eval(uniform_model, TUNING_TRAIN, TUNING_TEST, k=10)
        assert best["precision"] >= uniform["precision@10"]
        assert best["recall"] >= uniform["recall@10"]
        # «хорошая» компонента доминирует → лучший вес на ней полный
        assert best["weights"]["good"] == pytest.approx(1.0)

    def test_empty_components_raises(self):
        with pytest.raises(ValueError, match="компонент"):
            grid_search_weights(
                TUNING_TRAIN, TUNING_TEST, items=None, components={}
            )


class TestSetWeights:
    def test_changes_weights_without_refit(self):
        good, bad = StubModel(GOOD_RECS, "good"), StubModel(BAD_RECS, "bad")
        model = HybridRecommender(
            components={"good": good, "bad": bad}, weights={"good": 0.5, "bad": 0.5}
        )
        model.fit(TUNING_TRAIN)
        ret = model.set_weights({"good": 1.0, "bad": 0.0})
        assert ret is model
        assert good.fit_calls == 1 and bad.fit_calls == 1
        # вес bad=0 → компонента не спрашивается, итог только от good
        assert model.recommend(1, k=10) == [(1, 1.0), (2, 0.5), (3, 0.0)]

    def test_before_fit_raises(self):
        model = HybridRecommender(
            components={"a": StubModel(GOOD_RECS, "a")}, weights={"a": 1.0}
        )
        with pytest.raises(RuntimeError, match="fit"):
            model.set_weights({"a": 1.0})

    def test_unknown_key_raises(self):
        model = HybridRecommender(
            components={"a": StubModel(GOOD_RECS, "a")}, weights={"a": 1.0}
        ).fit(TUNING_TRAIN)
        with pytest.raises(ValueError, match="typo"):
            model.set_weights({"typo": 1.0})

    def test_negative_weight_raises(self):
        model = HybridRecommender(
            components={"a": StubModel(GOOD_RECS, "a")}, weights={"a": 1.0}
        ).fit(TUNING_TRAIN)
        with pytest.raises(ValueError, match="неотрицательными"):
            model.set_weights({"a": -0.5})


class TestDefaultWeightsWork:
    def test_default_weights_are_valid_and_hybrid_works(self):
        """Гибрид с дефолтными (обновлёнными tuning-ом) весами работает."""
        assert set(DEFAULT_HYBRID_WEIGHTS) == {"item_cf", "svd", "content"}
        assert sum(DEFAULT_HYBRID_WEIGHTS.values()) == pytest.approx(1.0)
        assert all(w >= 0.0 for w in DEFAULT_HYBRID_WEIGHTS.values())

        train = make_ratings(
            [(1, 1, 5.0, 0), (1, 2, 4.0, 0), (2, 2, 5.0, 0), (2, 3, 4.0, 0)]
        )
        items = pd.DataFrame.from_records(
            [(1, "A (1995)", "Comedy"), (2, "B (1995)", "Comedy|Drama"),
             (3, "C (1995)", "Drama"), (4, "D (1995)", "Action")],
            columns=["item_id", "title", "genres"],
        )
        model = HybridRecommender(weights=dict(DEFAULT_HYBRID_WEIGHTS)).fit(train, items)
        recs = model.recommend(1, k=10)
        assert recs, "гибрид с дефолтными весами должен давать рекомендации"
        assert all(isinstance(item, int) for item, _ in recs)
        # просмотренные айтемы исключены
        assert {1, 2} & {item for item, _ in recs} == set()
