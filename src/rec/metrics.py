"""Метрики качества рекомендаций: регрессия (rmse/mae) и ранжирование (P@k/R@k)."""
import numpy as np
import pandas as pd


def rmse(y_true, y_pred) -> float:
    """Root Mean Squared Error."""
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def mae(y_true, y_pred) -> float:
    """Mean Absolute Error."""
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return float(np.mean(np.abs(y_true - y_pred)))


def precision_at_k(
    recommended: dict[int, list[int]],
    relevant: dict[int, set[int]],
    k: int = 10,
) -> float:
    """Precision@k, усреднённый по пользователям, у кого есть recommended-список.

    Пользователи без relevant-айтемов считаются с precision 0, если у них
    есть рекомендации (строгий вариант).
    """
    precisions = []
    for user_id, recs in recommended.items():
        top_k = list(recs)[:k]
        if not top_k:
            continue
        hits = sum(1 for item in top_k if item in relevant.get(user_id, set()))
        precisions.append(hits / len(top_k))
    return float(np.mean(precisions)) if precisions else 0.0


def recall_at_k(
    recommended: dict[int, list[int]],
    relevant: dict[int, set[int]],
    k: int = 10,
) -> float:
    """Recall@k, усреднённый по пользователям с непустым relevant-набором."""
    recalls = []
    for user_id, rel in relevant.items():
        if not rel:
            continue
        top_k = list(recommended.get(user_id, []))[:k]
        hits = sum(1 for item in top_k if item in rel)
        recalls.append(hits / len(rel))
    return float(np.mean(recalls)) if recalls else 0.0


def relevant_from_test(test: pd.DataFrame, threshold: float = 4.0) -> dict[int, set[int]]:
    """Айтемы теста с rating >= threshold, сгруппированные по пользователю."""
    good = test[test["rating"] >= threshold]
    return good.groupby("user_id")["item_id"].apply(set).to_dict()


def ranking_eval(
    model,
    train: pd.DataFrame,
    test: pd.DataFrame,
    k: int = 10,
    threshold: float = 4.0,
) -> dict[str, float]:
    """Оценивает модель как ранжировщик: precision@k и recall@k.

    Для каждого пользователя теста, у которого есть relevant-айтемы,
    вызывает model.recommend(user_id, k); усредняет метрики.
    """
    relevant = relevant_from_test(test, threshold=threshold)
    recommended: dict[int, list[int]] = {}
    for user_id in relevant:
        recs = model.recommend(int(user_id), k)
        recommended[user_id] = [item for item, _score in recs]
    return {
        f"precision@{k}": precision_at_k(recommended, relevant, k=k),
        f"recall@{k}": recall_at_k(recommended, relevant, k=k),
    }
