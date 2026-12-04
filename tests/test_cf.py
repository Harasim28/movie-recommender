"""Тесты коллаборативной фильтрации (rec.cf) на игрушечных данных."""
import math

import pandas as pd
import pytest

from rec import COLS, Recommender, ranking_eval
from rec.cf import ItemCFRecommender, UserCFRecommender

# UserCF-игрушка: u1 и u2/u3 похожи, u4 ортогонален всем.
USERCF_TOY = [
    (1, 10, 5.0, 0),
    (1, 11, 3.0, 0),
    (1, 12, 4.0, 0),
    (2, 10, 5.0, 0),
    (2, 11, 3.0, 0),
    (2, 13, 2.0, 0),
    (3, 10, 4.0, 0),
    (3, 11, 2.0, 0),
    (3, 13, 1.0, 0),
    (4, 12, 5.0, 0),
    (4, 14, 1.0, 0),
]
# UserCF-игрушка для проверки порядка при равных score: у u1
# прогнозы для 12 и 13 равны.
USERCF_TIE_TOY = [
    (1, 10, 5.0, 0),
    (1, 11, 3.0, 0),
    (2, 10, 5.0, 0),
    (2, 12, 3.0, 0),
    (2, 13, 3.0, 0),
]
# ItemCF-игрушка: единственная положительная близость с item 100 —
# у 103 (sim = 5/(3*sqrt(10))) и у 101 (sim = 1/sqrt(6)); item 102
# не имеет положительных соседей.
ITEMCF_TOY = [
    (1, 100, 5.0, 0),
    (1, 101, 4.0, 0),
    (1, 102, 1.0, 0),
    (2, 100, 4.0, 0),
    (2, 101, 5.0, 0),
    (2, 102, 2.0, 0),
    (3, 100, 5.0, 0),
    (3, 101, 4.0, 0),
    (3, 102, 2.0, 0),
    (3, 103, 5.0, 0),
    (4, 100, 1.0, 0),
    (4, 101, 2.0, 0),
    (4, 103, 1.0, 0),
]
# ItemCF-игрушка с изолированным кластером: 200/201 не co-rated с
# 100/101/102/103 — никогда не рекомендуются.
ITEMCF_ISOLATED_TOY = [
    (1, 100, 5.0, 0),
    (1, 101, 4.0, 0),
    (1, 102, 3.0, 0),
    (2, 100, 5.0, 0),
    (2, 101, 4.0, 0),
    (2, 103, 5.0, 0),
    (3, 100, 4.0, 0),
    (3, 101, 3.0, 0),
    (4, 200, 5.0, 0),
    (4, 201, 4.0, 0),
]


def make_ratings(rows: list[tuple[int, int, float, int]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows, columns=COLS)


class TestUserCF:
    def test_fit_returns_self_and_name(self):
        model = UserCFRecommender()
        assert model.name == "user_cf"
        assert model.fit(make_ratings(USERCF_TOY)) is model

    def test_single_neighbor_prediction_is_mean_plus_centered(self):
        # k=1: ближайший к u1 — u2 (u3 симметричен, но stable-порядок
        # выбирает по возрастанию id). Прогноз для единственного
        # непросмотренного айтема 13: mean_u + (r_2,13 - mean_2)
        # = 4 + (2 - 10/3) = 8/3.
        model = UserCFRecommender(k_neighbors=1).fit(make_ratings(USERCF_TOY))
        recs = model.recommend(1, k=5)
        assert recs == [(13, pytest.approx(8 / 3))]

    def test_exclude_seen_false_predicts_seen_items(self):
        # без exclude_seen оцениваются и уже просмотренные айтемы u2:
        # 10 -> 4 + (5 - 10/3); 11 -> 4 + (3 - 10/3); 13 -> 8/3.
        model = UserCFRecommender(k_neighbors=1).fit(make_ratings(USERCF_TOY))
        recs = model.recommend(1, k=5, exclude_seen=False)
        assert [item for item, _ in recs] == [10, 11, 13]
        assert recs[0][1] == pytest.approx(17 / 3)
        assert recs[1][1] == pytest.approx(11 / 3)
        assert recs[2][1] == pytest.approx(8 / 3)

    def test_seen_items_never_recommended(self):
        model = UserCFRecommender().fit(make_ratings(USERCF_TOY))
        recs = model.recommend(1, k=10)
        assert {10, 11, 12}.isdisjoint({item for item, _ in recs})

    def test_scores_sorted_desc_and_k_respected(self):
        model = UserCFRecommender(k_neighbors=1).fit(make_ratings(USERCF_TOY))
        recs = model.recommend(1, k=2, exclude_seen=False)
        assert len(recs) <= 2
        scores = [score for _, score in recs]
        assert scores == sorted(scores, reverse=True)

    def test_ties_broken_by_item_id(self):
        # прогнозы u1 для 12 и 13 равны (10/3): первым идёт меньший item_id.
        model = UserCFRecommender(k_neighbors=1).fit(make_ratings(USERCF_TIE_TOY))
        recs = model.recommend(1, k=5)
        assert [item for item, _ in recs] == [12, 13]
        assert recs[0][1] == pytest.approx(10 / 3)
        assert recs[1][1] == pytest.approx(10 / 3)

    def test_zero_similarity_user_gets_no_recommendations(self):
        # u4 ортогонален всем (близости 0) — рекомендаций нет.
        model = UserCFRecommender().fit(make_ratings(USERCF_TOY))
        assert model.recommend(4, k=5) == []

    def test_unknown_user_returns_empty(self):
        model = UserCFRecommender().fit(make_ratings(USERCF_TOY))
        assert model.recommend(999) == []

    def test_rating_equal_to_neighbor_mean_predicted_as_own_mean(self):
        # u2 ставит 12 ровно свою среднюю (4): центрированная оценка —
        # явный нуль, прогноз для u1 = mean_u = 4.0.
        rows = [
            (1, 10, 5.0, 0),
            (1, 11, 3.0, 0),
            (2, 10, 5.0, 0),
            (2, 11, 3.0, 0),
            (2, 12, 4.0, 0),
        ]
        model = UserCFRecommender(k_neighbors=1).fit(make_ratings(rows))
        recs = model.recommend(1, k=5)
        assert recs == [(12, pytest.approx(4.0))]

    def test_invalid_similarity_raises(self):
        with pytest.raises(ValueError):
            UserCFRecommender(similarity="pearson")

    def test_invalid_k_neighbors_raises(self):
        with pytest.raises(ValueError):
            UserCFRecommender(k_neighbors=0)

    def test_protocol_conformance_and_items_arg(self):
        model: Recommender = UserCFRecommender()
        items = pd.DataFrame.from_records(
            [(10, "a", "g"), (11, "b", "g")],
            columns=["item_id", "title", "genres"],
        )
        model.fit(make_ratings(USERCF_TOY), items=items)
        assert model.name == "user_cf"


class TestItemCF:
    def test_fit_returns_self_and_name(self):
        model = ItemCFRecommender()
        assert model.name == "item_cf"
        assert model.fit(make_ratings(ITEMCF_TOY)) is model

    def test_score_is_similarity_times_rating_sum(self):
        # u1 оценил 100 на 5; единственный положительный сосед 100 —
        # 103 с sim = 5/(3*sqrt(10)). score(103) = 5 * 5/(3*sqrt(10)).
        model = ItemCFRecommender().fit(make_ratings(ITEMCF_TOY))
        recs = model.recommend(1, k=5)
        assert [item for item, _ in recs] == [103]
        assert recs[0][1] == pytest.approx(25 / (3 * math.sqrt(10)))

    def test_seen_items_never_recommended(self):
        model = ItemCFRecommender().fit(make_ratings(ITEMCF_TOY))
        recs = model.recommend(1, k=10, exclude_seen=False)
        # без фильтра просмотренные присутствуют в кандидатах
        assert {100, 101} <= {item for item, _ in recs}
        # с фильтром — нет
        recs = model.recommend(1, k=10)
        assert {100, 101, 102}.isdisjoint({item for item, _ in recs})

    def test_k_neighbors_limits_candidate_items(self):
        # соседи 100: [103, 101]. При k=1 айтем 101 не набирает score
        # от рейтинга 100; при k=2 — набирает sim(100,101)*rating.
        model_k1 = ItemCFRecommender(k_neighbors=1).fit(make_ratings(ITEMCF_TOY))
        recs = model_k1.recommend(4, k=10, exclude_seen=False)
        assert 101 not in {item for item, _ in recs}
        assert dict(recs)[100] == pytest.approx(2 / math.sqrt(6) + 5 / (3 * math.sqrt(10)))
        assert dict(recs)[103] == pytest.approx(5 / (3 * math.sqrt(10)))

        model_k2 = ItemCFRecommender(k_neighbors=2).fit(make_ratings(ITEMCF_TOY))
        recs = model_k2.recommend(4, k=10, exclude_seen=False)
        assert dict(recs)[101] == pytest.approx(1 / math.sqrt(6))

    def test_scores_sorted_desc(self):
        model = ItemCFRecommender(k_neighbors=2).fit(make_ratings(ITEMCF_TOY))
        recs = model.recommend(4, k=10, exclude_seen=False)
        scores = [score for _, score in recs]
        assert scores == sorted(scores, reverse=True)

    def test_isolated_cluster_never_recommended(self):
        # 200/201 не co-rated ни с чем из кластера 100-103: у них нет
        # ненулевых близостей с ним, а внутри кластера близость 200-201
        # отрицательна. Единственная рекомендация u1 — 103 (sim = 2/7).
        model = ItemCFRecommender().fit(make_ratings(ITEMCF_ISOLATED_TOY))
        for exclude in (True, False):
            recs = model.recommend(1, k=10, exclude_seen=exclude)
            items = {item for item, _ in recs}
            assert {200, 201}.isdisjoint(items)
        recs = model.recommend(1, k=10)
        assert [item for item, _ in recs] == [103]
        assert recs[0][1] == pytest.approx(10 / 7)

    def test_no_positive_neighbors_user_gets_no_recommendations(self):
        # u2 изолированного кластера оценил только 200/201 с отрицательной
        # взаимной близостью — рекомендаций нет.
        model = ItemCFRecommender().fit(make_ratings(ITEMCF_ISOLATED_TOY))
        assert model.recommend(4, k=5) == []

    def test_unknown_user_returns_empty(self):
        model = ItemCFRecommender().fit(make_ratings(ITEMCF_TOY))
        assert model.recommend(999) == []

    def test_protocol_conformance_and_items_arg(self):
        model: Recommender = ItemCFRecommender()
        items = pd.DataFrame.from_records(
            [(100, "a", "g")], columns=["item_id", "title", "genres"]
        )
        model.fit(make_ratings(ITEMCF_TOY), items=items)
        assert model.name == "item_cf"


class TestBothModelsContract:
    def test_recommender_protocol_structural(self):
        # обе модели удовлетворяют Protocol Recommender
        for model in (UserCFRecommender(), ItemCFRecommender()):
            assert hasattr(model, "name")
            assert hasattr(model, "fit")
            assert hasattr(model, "recommend")

    def test_ranking_eval_with_user_cf(self):
        # u1 рекомендует 13 (P=1/1), у u4 соседей нет → R=0/1;
        # precision по пользователям с рекомендациями: 1.0.
        train = make_ratings(USERCF_TOY)
        test = make_ratings([(1, 13, 5.0, 0), (4, 14, 5.0, 0)])
        model = UserCFRecommender(k_neighbors=1).fit(train)
        scores = ranking_eval(model, train, test, k=1)
        assert scores["precision@1"] == pytest.approx(1.0)
        assert scores["recall@1"] == pytest.approx(0.5)

    def test_ranking_eval_with_item_cf(self):
        train = make_ratings(ITEMCF_TOY)
        test = make_ratings([(1, 103, 5.0, 0)])
        model = ItemCFRecommender().fit(train)
        scores = ranking_eval(model, train, test, k=1)
        assert scores["precision@1"] == pytest.approx(1.0)
        assert scores["recall@1"] == pytest.approx(1.0)
