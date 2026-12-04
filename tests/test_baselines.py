"""Тесты наивных бейзлайнов (rec.baselines): популярность и случай."""
import pandas as pd
import pytest

from rec import COLS, Recommender
from rec.baselines import PopularityRecommender, RandomRecommender


def make_ratings(rows: list[tuple[int, int, float, int]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows, columns=COLS)


class TestPopularity:
    def test_top_k_excludes_seen_and_deterministic(self):
        # item 12 лучший, 13 второй, 10/11 — seen у user 1.
        train = make_ratings(
            [
                (1, 10, 3.0, 0),
                (1, 11, 3.0, 0),
                (2, 10, 3.0, 0),
                (2, 12, 5.0, 0),
                (2, 13, 4.5, 0),
                (3, 11, 3.0, 0),
                (3, 12, 4.5, 0),
                (3, 13, 4.0, 0),
            ]
        )
        model = PopularityRecommender().fit(train)
        recs = model.recommend(1, k=5)
        # только 12 и 13 не оценены user 1
        assert [item for item, _score in recs] == [12, 13]
        # та же модель и новый инстанс на тех же данных — тот же список
        assert model.recommend(1, k=5) == recs
        assert PopularityRecommender().fit(train).recommend(1, k=5) == recs
        # scores убывают
        assert recs[0][1] > recs[1][1]

    def test_tie_break_by_item_id(self):
        # 10 и 11 с одинаковой историей оценок: при exclude_seen=False
        # порядок при равном рейтинге — по возрастанию item_id.
        train = make_ratings(
            [(u, i, 4.0, 0) for u in (1, 2, 3) for i in (10, 11)]
        )
        model = PopularityRecommender().fit(train)
        recs = model.recommend(99, k=5, exclude_seen=False)
        assert [item for item, _score in recs] == [10, 11]

    def test_unknown_user_gets_global_top(self):
        train = make_ratings([(1, 10, 4.0, 0), (2, 11, 5.0, 0)])
        recs = PopularityRecommender().fit(train).recommend(999, k=1)
        assert recs[0][0] == 11

    def test_bayesian_prior_penalizes_single_rating(self):
        # item 100: одна оценка 5.0; item 200: 100 оценок 4.5;
        # item 300: 100 оценок 1.0 тянут глобальное среднее вниз.
        train = make_ratings(
            [(1, 100, 5.0, 0)]
            + [(u, 200, 4.5, 0) for u in range(2, 102)]
            + [(u, 300, 1.0, 0) for u in range(102, 202)]
        )
        recs = PopularityRecommender().fit(train).recommend(999, k=3)
        assert recs[0][0] == 200
        # а без байесовского априора (C=0) одиночная 5.0 вырвалась бы вперёд
        plain = PopularityRecommender(prior_weight=0.0).fit(train)
        assert plain.recommend(999, k=3)[0][0] == 100

    def test_fit_returns_self_and_empty_train(self):
        model = PopularityRecommender()
        assert model.fit(make_ratings([(1, 1, 4.0, 0)])) is model
        empty = PopularityRecommender().fit(make_ratings([(1, 1, 4.0, 0)]).iloc[:0])
        assert empty.recommend(1, k=5) == []

    def test_k_zero_and_negative(self):
        train = make_ratings([(1, 10, 4.0, 0), (2, 11, 5.0, 0)])
        model = PopularityRecommender().fit(train)
        assert model.recommend(1, k=0) == []
        assert model.recommend(1, k=-1) == []

    def test_invalid_prior_weight(self):
        with pytest.raises(ValueError):
            PopularityRecommender(prior_weight=-1.0)


class TestRandom:
    def test_reproducible_with_same_seed(self):
        train = make_ratings(
            [(1, i, 4.0, 0) for i in range(1, 11)]
            + [(2, i, 3.0, 0) for i in range(6, 16)]
        )
        m1 = RandomRecommender(seed=7).fit(train)
        m2 = RandomRecommender(seed=7).fit(train)
        assert m1.recommend(1, k=5) == m2.recommend(1, k=5)
        assert m1.recommend(2, k=5) == m2.recommend(2, k=5)
        # повторный вызов того же инстанса — тот же результат (сид per call)
        assert m1.recommend(1, k=5) == m1.recommend(1, k=5)

    def test_excludes_seen(self):
        train = make_ratings(
            [(1, i, 4.0, 0) for i in range(1, 11)]
            + [(2, i, 3.0, 0) for i in range(6, 16)]
        )
        model = RandomRecommender().fit(train)
        recs1 = model.recommend(1, k=10)
        # user 1 оценил 1..10; пул = union минус seen = {11..15}
        assert {item for item, _score in recs1} == {11, 12, 13, 14, 15}
        recs2 = model.recommend(2, k=10)
        assert {item for item, _score in recs2} == {1, 2, 3, 4, 5}
        # при exclude_seen=False пул — весь универсум
        assert len(model.recommend(1, k=15, exclude_seen=False)) == 15

    def test_different_seeds_differ(self):
        # user 2 расширяет универсум до 1..15, пул для user 1 = {11..15}
        train = make_ratings(
            [(1, i, 4.0, 0) for i in range(1, 11)]
            + [(2, i, 3.0, 0) for i in range(11, 16)]
        )
        m_a = RandomRecommender(seed=1).fit(train)
        m_b = RandomRecommender(seed=2).fit(train)
        assert m_a.recommend(1, k=5) != m_b.recommend(1, k=5)

    def test_k_zero_and_empty_universe(self):
        train = make_ratings([(1, 10, 4.0, 0)])
        model = RandomRecommender().fit(train)
        assert model.recommend(1, k=0) == []
        # user 1 оценил единственный айтем универсума — пул пуст
        assert model.recommend(1, k=5) == []
        assert model.recommend(2, k=5) == [(10, 1.0)]


class TestContract:
    def test_baselines_satisfy_recommender_protocol(self):
        train = make_ratings(
            [(1, 10, 4.0, 0), (1, 11, 3.0, 0), (2, 10, 5.0, 0), (2, 12, 4.5, 0)]
        )
        for model in (PopularityRecommender(), RandomRecommender()):
            typed: Recommender = model.fit(train)
            assert typed.name in {"popularity", "random"}
            recs = typed.recommend(1, k=2)
            assert len(recs) <= 2
            assert all(isinstance(item, int) for item, _score in recs)
