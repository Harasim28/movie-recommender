"""Публичный API пакета rec: контракт моделей, данные, метрики."""
from rec.base import Recommender
from rec.data import COLS, load_items, load_ratings, train_test_split_ratings
from rec.metrics import (
    mae,
    precision_at_k,
    ranking_eval,
    recall_at_k,
    relevant_from_test,
    rmse,
)

__all__ = [
    "Recommender",
    "COLS",
    "load_ratings",
    "load_items",
    "train_test_split_ratings",
    "rmse",
    "mae",
    "precision_at_k",
    "recall_at_k",
    "relevant_from_test",
    "ranking_eval",
]
