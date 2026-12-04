"""CLI movie-recommender: train / evaluate / refresh / serve.

Запуск: ``python -m src.cli <команда> --help``. При запуске каталог src/
добавляется в sys.path, поэтому команды работают и как
``python src/cli.py`` из корня проекта.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Позволяет `python -m src.cli` / `python src/cli.py` видеть пакеты
# rec/store/api (те же имена, что в тестах через conftest).
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

MODEL_NAMES = ("item_cf", "svd", "content", "hybrid", "popularity", "random")
DEFAULT_DATA_DIR = "data/ml-latest-small"
DEFAULT_DB_PATH = "data/movie_rec.db"
DEFAULT_K = 10


def build_model(name: str, train, items):
    """Собирает и обучает модель по имени (см. MODEL_NAMES)."""
    if name == "hybrid":
        from rec.factory import build_default

        return build_default(train, items)
    if name == "item_cf":
        from rec.cf import ItemCFRecommender

        model = ItemCFRecommender()
    elif name == "svd":
        from rec.mf import SVDRecommender

        model = SVDRecommender()
    elif name == "content":
        from rec.content import ContentBasedRecommender

        model = ContentBasedRecommender()
    elif name == "popularity":
        from rec.baselines import PopularityRecommender

        model = PopularityRecommender()
    elif name == "random":
        from rec.baselines import RandomRecommender

        model = RandomRecommender()
    else:
        raise ValueError(f"unknown model: {name!r} (expected one of {MODEL_NAMES})")
    return model.fit(train, items)


def cmd_train(args: argparse.Namespace) -> None:
    """Обучает модель, сохраняет данные и top-N рекомендаций в БД."""
    import pandas as pd  # noqa: F401  (порядок импортов с ленивыми rec/store)

    from rec.data import load_items, load_ratings
    from store.db import Store

    ratings = load_ratings(args.data_dir)
    items = load_items(args.data_dir)
    model = build_model(args.model, ratings, items)

    store = Store(args.out)
    store.upsert_items(items)
    store.upsert_ratings(ratings)
    store.register_model(
        args.model,
        params={"data_dir": args.data_dir, "model": args.model, "k": DEFAULT_K},
    )
    for user_id in sorted(int(u) for u in ratings["user_id"].unique()):
        store.save_recommendations(user_id, model.recommend(user_id, DEFAULT_K), args.model)
    print(
        f"model={args.model} trained on {len(ratings)} ratings,"
        f" top-{DEFAULT_K} for {ratings['user_id'].nunique()} users -> {args.out}"
    )


def cmd_evaluate(args: argparse.Namespace) -> None:
    """Печатает таблицу RMSE/MAE/Precision@k/Recall@k по моделям."""
    from rec.data import load_items, load_ratings, train_test_split_ratings
    from rec.metrics import mae, ranking_eval, rmse

    ratings = load_ratings(args.data_dir)
    items = load_items(args.data_dir)
    train, test = train_test_split_ratings(ratings, test_size=args.test_size)

    header = (
        f"{'model':<10} {'RMSE':>8} {'MAE':>8}"
        f" {'P@' + str(args.k):>10} {'R@' + str(args.k):>10}"
    )
    print(header)
    print("-" * len(header))
    y_true = test["rating"].to_numpy()
    for name in MODEL_NAMES:
        model = build_model(name, train, items)
        predict = getattr(model, "predict", None)
        if callable(predict):
            y_pred = predict(
                test["user_id"].to_numpy(), test["item_id"].to_numpy()
            )
            rmse_value, mae_value = rmse(y_true, y_pred), mae(y_true, y_pred)
            rmse_cell, mae_cell = f"{rmse_value:.4f}", f"{mae_value:.4f}"
        else:
            # item_cf/content/hybrid не предсказывают рейтинги (только ранжируют).
            rmse_cell = mae_cell = "-"
        rank = ranking_eval(model, train, test, k=args.k)
        print(
            f"{name:<10} {rmse_cell:>8} {mae_cell:>8}"
            f" {rank[f'precision@{args.k}']:>10.4f} {rank[f'recall@{args.k}']:>10.4f}"
        )


def cmd_refresh(args: argparse.Namespace) -> None:
    """Пересобирает гибрид на свежих данных через store.update.refresh."""
    import importlib

    from rec.factory import build_default
    from store.db import Store

    refresh = importlib.import_module("store.update").refresh
    store = Store(args.db)
    result = refresh(store, args.data_dir, build_default, "hybrid", args.k)
    summary = result if isinstance(result, dict) else {}
    print(f"refresh done: db={args.db} data_dir={args.data_dir} k={args.k}")
    for key, value in summary.items():
        print(f"  {key}: {value}")


def cmd_serve(args: argparse.Namespace) -> None:
    """Поднимает API (uvicorn)."""
    import uvicorn

    from api.app import create_app

    uvicorn.run(create_app(store_path=args.db), host=args.host, port=args.port)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="src.cli", description="Movie recommender: обучение, оценка, API."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    train = sub.add_parser("train", help="обучить модель и записать в БД")
    train.add_argument("--data-dir", default=DEFAULT_DATA_DIR, help="каталог MovieLens")
    train.add_argument(
        "--model", choices=MODEL_NAMES, default="hybrid", help="модель (default hybrid)"
    )
    train.add_argument("--out", default=DEFAULT_DB_PATH, help="путь к SQLite-БД")
    train.set_defaults(func=cmd_train)

    evaluate = sub.add_parser("evaluate", help="таблица метрик по моделям")
    evaluate.add_argument("--data-dir", default=DEFAULT_DATA_DIR, help="каталог MovieLens")
    evaluate.add_argument("--k", type=int, default=DEFAULT_K, help="k для P@k/R@k")
    evaluate.add_argument(
        "--test-size", type=float, default=0.2, help="доля теста в сплите"
    )
    evaluate.set_defaults(func=cmd_evaluate)

    refresh = sub.add_parser("refresh", help="пересобрать модель на свежих данных")
    refresh.add_argument("--db", default=DEFAULT_DB_PATH, help="путь к SQLite-БД")
    refresh.add_argument("--data-dir", default=DEFAULT_DATA_DIR, help="каталог MovieLens")
    refresh.add_argument("--k", type=int, default=DEFAULT_K, help="размер top-N")
    refresh.set_defaults(func=cmd_refresh)

    serve = sub.add_parser("serve", help="запустить HTTP API (uvicorn)")
    serve.add_argument("--db", default=DEFAULT_DB_PATH, help="путь к SQLite-БД")
    serve.add_argument("--host", default="127.0.0.1", help="хост (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8000, help="порт (default 8000)")
    serve.set_defaults(func=cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
