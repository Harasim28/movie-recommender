"""Тесты контентной модели (rec.content) и гибрида (rec.hybrid)."""
import pandas as pd
import pytest

from rec.content import ContentBasedRecommender
from rec.data import COLS
from rec.hybrid import DEFAULT_HYBRID_WEIGHTS, HybridRecommender


def make_ratings(rows: list[tuple[int, int, float, int]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows, columns=COLS)


def make_items(rows: list[tuple[int, str, str]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows, columns=["item_id", "title", "genres"])


GENRE_ITEMS = make_items(
    [
        (1, "Toy Story (1995)", "Animation|Children|Comedy"),
        (2, "Jumanji (1995)", "Adventure|Children"),
        (3, "Grumpier Old Men (1995)", "Comedy|Romance"),
        (4, "Heat (1995)", "Action|Crime|Thriller"),
        (5, "Bad Boys (1995)", "Action|Comedy"),
    ]
)


class TestContentBasedRecommender:
    def test_name_and_fit_returns_self(self):
        train = make_ratings([(1, 1, 5.0, 0), (1, 2, 4.0, 0)])
        model = ContentBasedRecommender()
        assert model.name == "content"
        assert model.fit(train, GENRE_ITEMS) is model

    def test_recommend_prefers_genre_overlap_and_excludes_seen(self):
        # user 1 высоко оценил Comedy/Children-фильмы 1 и 2
        train = make_ratings([(1, 1, 5.0, 0), (1, 2, 4.0, 0)])
        recs = ContentBasedRecommender().fit(train, GENRE_ITEMS).recommend(1, k=10)
        assert [item for item, _score in recs] == [5, 3, 4]
        # item 4 (Action|Crime|Thriller) не пересекается с профилем → скор 0
        assert recs[2] == (4, pytest.approx(0.0))
        assert recs[0][1] > recs[1][1] > 0.0
        # просмотренные 1 и 2 исключены
        assert {1, 2} & {item for item, _ in recs} == set()

    def test_exclude_seen_flag_returns_seen_items(self):
        train = make_ratings([(1, 1, 5.0, 0), (1, 2, 4.0, 0)])
        model = ContentBasedRecommender().fit(train, GENRE_ITEMS)
        # с exclude_seen=False просмотренные снова кандидаты; item 1 — ближайший
        with_seen = model.recommend(1, k=10, exclude_seen=False)
        assert with_seen[0][0] == 1
        assert 1 not in {item for item, _ in model.recommend(1, k=10)}

    def test_use_year_reduces_score_for_distant_year(self):
        items = make_items(
            [
                (1, "Old Comedy (1995)", "Comedy"),
                (2, "New Comedy (2005)", "Comedy"),
                (3, "Old Action (1995)", "Action"),
            ]
        )
        train = make_ratings([(7, 1, 5.0, 0)])
        with_year = ContentBasedRecommender(use_year=True).fit(train, items).recommend(7)
        without_year = ContentBasedRecommender(use_year=False).fit(train, items).recommend(7)
        scores_with = dict(with_year)
        scores_without = dict(without_year)
        # тот же жанр, но год дальше от профиля → скор ниже, чем при чистых жанрах
        assert 0.0 < scores_with[2] < scores_without[2] == pytest.approx(1.0)
        assert scores_with[3] == pytest.approx(0.0) == scores_without[3]

    def test_max_features_limits_genre_vocabulary(self):
        items = make_items(
            [
                (1, "A (1995)", "Comedy|Drama"),
                (2, "B (1995)", "Drama"),
                (3, "C (1995)", "Comedy"),
            ]
        )
        train = make_ratings([(9, 2, 5.0, 0)])  # user смотрел только Drama
        # max_features=1 оставляет только самый частый жанр (Comedy, df=2);
        # профиль user'а по нему нулевой → рекомендаций нет
        assert ContentBasedRecommender(max_features=1).fit(train, items).recommend(9) == []
        # без ограничения Drama в словаре → ближайший A (Comedy|Drama), C скор 0
        recs = ContentBasedRecommender().fit(train, items).recommend(9)
        assert [item for item, _score in recs] == [1, 3]
        assert recs[0][1] > recs[1][1] == pytest.approx(0.0)

    def test_unknown_user_returns_empty(self):
        train = make_ratings([(1, 1, 5.0, 0)])
        model = ContentBasedRecommender().fit(train, GENRE_ITEMS)
        assert model.recommend(42) == []

    def test_fit_requires_items(self):
        train = make_ratings([(1, 1, 5.0, 0)])
        with pytest.raises(ValueError):
            ContentBasedRecommender().fit(train, None)

    def test_invalid_max_features_raises(self):
        with pytest.raises(ValueError):
            ContentBasedRecommender(max_features=0)


class StubModel:
    """Заглушка компоненты: фиксированный список, флаги fit/receive фиксируются."""

    def __init__(self, recs: list[tuple[int, float]], name: str = "stub") -> None:
        self.name = name
        self._recs = list(recs)
        self.fit_calls = 0
        self.received_items: pd.DataFrame | None = None
        self.last_args: tuple[int, int, bool] | None = None

    def fit(self, train: pd.DataFrame, items: pd.DataFrame | None = None) -> "StubModel":
        self.fit_calls += 1
        self.received_items = items
        return self

    def recommend(
        self, user_id: int, k: int = 10, exclude_seen: bool = True
    ) -> list[tuple[int, float]]:
        self.last_args = (user_id, k, exclude_seen)
        return self._recs[:k]


# A: скоры убывают по item_id; B: почти обратный порядок с другим масштабом.
STUB_A_RECS = [(1, 10.0), (2, 8.0), (3, 6.0), (4, 4.0), (5, 2.0)]
STUB_B_RECS = [(3, 10.0), (4, 9.0), (5, 8.0), (1, 1.0), (2, 0.0)]

# train без пересечений со списками заглушек (user 99 не в train)
HYBRID_TRAIN = make_ratings([(1, 10, 4.0, 0), (1, 11, 3.0, 0)])


def make_hybrid(
    weights: dict[str, float] | None,
    recs_a: list[tuple[int, float]] = STUB_A_RECS,
    recs_b: list[tuple[int, float]] = STUB_B_RECS,
) -> HybridRecommender:
    model = HybridRecommender(
        components={"a": StubModel(recs_a, "a"), "b": StubModel(recs_b, "b")},
        weights=weights,
    )
    return model.fit(HYBRID_TRAIN)


class TestHybridRecommender:
    def test_name_and_fit_returns_self(self):
        model = HybridRecommender(
            components={"a": StubModel(STUB_A_RECS, "a")}, weights={"a": 1.0}
        )
        assert model.name == "hybrid"
        assert model.fit(HYBRID_TRAIN) is model

    def test_default_weights_value(self):
        # веса подобраны grid-поиском (rec.tuning) на ml-latest-small, k=10:
        # P@10 0.0759 / R@10 0.0753 против item_cf 0.0568 / 0.0651
        assert DEFAULT_HYBRID_WEIGHTS == {"item_cf": 0.3, "svd": 0.7, "content": 0.0}

    def test_merge_is_weighted_sum_of_minmax_scores(self):
        # min-max: A → [1.0, .75, .5, .25, 0]; B → [0.1, 0.0, 1.0, 0.9, 0.8]
        # 0.5/0.5: item3 .75, item4 .575, item1 .55, item5 .4, item2 .375
        recs = make_hybrid({"a": 0.5, "b": 0.5}).recommend(99, k=10)
        assert [item for item, _score in recs] == [3, 4, 1, 5, 2]
        assert [score for _item, score in recs] == pytest.approx([0.75, 0.575, 0.55, 0.4, 0.375])

    def test_weight_1_dominates(self):
        # вес 1.0 у a → итог совпадает с min-max скорами a
        recs = make_hybrid({"a": 1.0, "b": 0.0}).recommend(99, k=10)
        assert [item for item, _score in recs] == [1, 2, 3, 4, 5]
        assert [score for _item, score in recs] == pytest.approx([1.0, 0.75, 0.5, 0.25, 0.0])
        recs_swapped = make_hybrid({"a": 0.0, "b": 1.0}).recommend(99, k=10)
        assert [item for item, _score in recs_swapped] == [3, 4, 5, 1, 2]
        assert [score for _item, score in recs_swapped] == pytest.approx([1.0, 0.9, 0.8, 0.1, 0.0])

    def test_asymmetric_weights_respected(self):
        # 0.75/0.25: item1 .775, item3 .625, item2 .5625, item4 .4125, item5 .2
        recs = make_hybrid({"a": 0.75, "b": 0.25}).recommend(99, k=10)
        assert [item for item, _score in recs] == [1, 3, 2, 4, 5]
        assert [score for _item, score in recs] == pytest.approx([0.775, 0.625, 0.5625, 0.4125, 0.2])

    def test_weights_none_gives_uniform(self):
        model = HybridRecommender(
            components={"a": StubModel(STUB_A_RECS, "a"), "b": StubModel(STUB_B_RECS, "b")}
        ).fit(HYBRID_TRAIN)
        recs = model.recommend(99, k=10)
        assert [item for item, _score in recs] == [3, 4, 1, 5, 2]

    def test_weights_for_subset_zero_others(self):
        recs = make_hybrid({"a": 1.0}).recommend(99, k=10)
        assert [item for item, _score in recs] == [1, 2, 3, 4, 5]

    def test_k_truncation(self):
        assert len(make_hybrid({"a": 0.5, "b": 0.5}).recommend(99, k=3)) == 3

    def test_fit_trains_components_and_passes_items(self):
        items = make_items([(10, "X (1995)", "Drama"), (11, "Y (1995)", "Comedy")])
        a, b = StubModel(STUB_A_RECS, "a"), StubModel(STUB_B_RECS, "b")
        HybridRecommender(components={"a": a, "b": b}, weights={"a": 0.5, "b": 0.5}).fit(
            HYBRID_TRAIN, items
        )
        assert a.fit_calls == 1 and b.fit_calls == 1
        assert a.received_items is items and b.received_items is items

    def test_exclude_seen_filters_seen_items(self):
        # user 1 видел item 3; заглушка игнорирует exclude_seen — фильтрует гибрид
        train = make_ratings([(1, 3, 5.0, 0)])
        model = HybridRecommender(
            components={"a": StubModel([(3, 10.0), (4, 5.0)], "a")}, weights={"a": 1.0}
        ).fit(train)
        assert model.recommend(1, k=10, exclude_seen=True) == [(4, 0.0)]
        assert model.recommend(1, k=10, exclude_seen=False) == [(3, 1.0), (4, 0.0)]

    def test_constant_scores_normalize_to_zero(self):
        recs = make_hybrid({"a": 1.0, "b": 0.0}, recs_a=[(2, 5.0), (1, 5.0)]).recommend(99)
        # равные скоры → min-max даёт 0; порядок по item_id
        assert recs == [(1, 0.0), (2, 0.0)]

    def test_unknown_weight_key_raises(self):
        model = HybridRecommender(
            components={"a": StubModel(STUB_A_RECS, "a")}, weights={"typo": 1.0}
        )
        with pytest.raises(ValueError, match="typo"):
            model.fit(HYBRID_TRAIN)

    def test_negative_weight_raises(self):
        model = HybridRecommender(
            components={"a": StubModel(STUB_A_RECS, "a")}, weights={"a": -0.5}
        )
        with pytest.raises(ValueError, match="неотрицательными"):
            model.fit(HYBRID_TRAIN)

    def test_recommend_before_fit_raises(self):
        model = HybridRecommender(
            components={"a": StubModel(STUB_A_RECS, "a")}, weights={"a": 1.0}
        )
        with pytest.raises(RuntimeError, match="fit"):
            model.recommend(1)
