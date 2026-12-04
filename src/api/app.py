"""FastAPI-приложение поверх Store: рекомендации, айтемы, оценки, метрики, refresh.

Путь к БД: аргумент `create_app(store_path=...)` или env `MOVIE_REC_DB`
(default `data/movie_rec.db`). Айтемы читаются напрямую из SQLite
(Store не отдаёт каталог айтемов целиком), остальные данные — через
`store.db.Store`.
"""
from __future__ import annotations

import importlib
import os
import sqlite3
import time
from contextlib import closing
from typing import Any

from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

DEFAULT_DB_PATH = "data/movie_rec.db"
DEFAULT_DATA_DIR = "data/ml-latest-small"

# Совпадает с порядком колонок ratings в store.db / rec.data.COLS.
_RATING_COLS = ["user_id", "item_id", "rating", "timestamp"]


# --- Pydantic-модели ответов/запросов -------------------------------------


class ItemOut(BaseModel):
    item_id: int
    title: str | None = None
    genres: str | None = None
    year: int | None = None


class ItemSearchOut(BaseModel):
    query: str
    limit: int
    items: list[ItemOut]


class RecommendationOut(BaseModel):
    item_id: int
    score: float
    rank: int


class RecommendationsOut(BaseModel):
    user_id: int
    model: str
    k: int
    items: list[RecommendationOut]


class RatingIn(BaseModel):
    user_id: int
    item_id: int
    rating: float = Field(ge=0.5, le=5.0)
    timestamp: int | None = None


class RatingOut(BaseModel):
    user_id: int
    item_id: int
    rating: float
    timestamp: int


class ModelOut(BaseModel):
    name: str
    params: dict[str, Any] = {}
    metrics: dict[str, Any] | None = None
    trained_at: str | None = None


class MetricsOut(BaseModel):
    models: list[ModelOut]


class HealthOut(BaseModel):
    status: str
    db: str
    counts: dict[str, int]


class RefreshRequest(BaseModel):
    k: int = Field(default=10, ge=1, le=100)
    model_name: str = "hybrid"


class RefreshSummary(BaseModel):
    status: str
    model_name: str
    k: int
    result: dict[str, Any] | None = None


# --- Прямые SQLite-чтения (items, counts, существование пользователя) -----


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _fetch_item(db_path: str, item_id: int) -> dict[str, Any] | None:
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT item_id, title, genres, year FROM items WHERE item_id = ?",
            (item_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def _search_items(db_path: str, query: str, limit: int) -> list[dict[str, Any]]:
    pattern = f"%{_escape_like(query)}%"
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT item_id, title, genres, year FROM items"
            " WHERE title LIKE ? ESCAPE '\\' ORDER BY item_id LIMIT ?",
            (pattern, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def _user_exists(db_path: str, user_id: int) -> bool:
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT 1 WHERE EXISTS(SELECT 1 FROM users WHERE user_id = ?)"
            " OR EXISTS(SELECT 1 FROM ratings WHERE user_id = ?)",
            (user_id, user_id),
        ).fetchone()
    return row is not None


_COUNT_NAMES = ("users", "items", "ratings", "recommendations", "models")


def _counts(db_path: str) -> dict[str, int]:
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT (SELECT COUNT(*) FROM users), (SELECT COUNT(*) FROM items),"
            " (SELECT COUNT(*) FROM ratings), (SELECT COUNT(*) FROM recommendations),"
            " (SELECT COUNT(*) FROM models)"
        ).fetchone()
    return {name: int(value) for name, value in zip(_COUNT_NAMES, row, strict=True)}


# --- Роуты -----------------------------------------------------------------

router = APIRouter()


@router.get("/health", response_model=HealthOut)
def health(request: Request) -> HealthOut:
    db_path: str = request.app.state.db_path
    return HealthOut(status="ok", db=db_path, counts=_counts(db_path))


@router.get("/users/{user_id}/recommendations", response_model=RecommendationsOut)
def user_recommendations(
    user_id: int,
    request: Request,
    k: int = Query(default=10, ge=1, le=100),
) -> RecommendationsOut:
    state = request.app.state
    if not _user_exists(state.db_path, user_id):
        raise HTTPException(status_code=404, detail=f"user {user_id} not found")
    recs: list[dict] = state.store.get_recommendations(user_id, model=state.model)
    items = [
        RecommendationOut(
            item_id=int(rec["item_id"]),
            score=float(rec["score"]),
            rank=int(rec["rank"]),
        )
        for rec in recs[:k]
    ]
    return RecommendationsOut(user_id=user_id, model=state.model, k=k, items=items)


@router.get("/items/{item_id}", response_model=ItemOut)
def get_item(item_id: int, request: Request) -> ItemOut:
    item = _fetch_item(request.app.state.db_path, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"item {item_id} not found")
    return ItemOut(**item)


@router.get("/items", response_model=ItemSearchOut)
def search_items(
    request: Request,
    query: str = "",
    limit: int = Query(default=20, ge=1, le=100),
) -> ItemSearchOut:
    items = _search_items(request.app.state.db_path, query, limit)
    return ItemSearchOut(
        query=query,
        limit=limit,
        items=[ItemOut(**item) for item in items],
    )


@router.post("/ratings", response_model=RatingOut)
def post_rating(payload: RatingIn, request: Request) -> RatingOut:
    import pandas as pd

    timestamp = payload.timestamp if payload.timestamp is not None else int(time.time())
    df = pd.DataFrame(
        [(payload.user_id, payload.item_id, payload.rating, timestamp)],
        columns=_RATING_COLS,
    )
    request.app.state.store.upsert_ratings(df)
    return RatingOut(
        user_id=payload.user_id,
        item_id=payload.item_id,
        rating=payload.rating,
        timestamp=timestamp,
    )


@router.get("/metrics", response_model=MetricsOut)
def metrics(request: Request) -> MetricsOut:
    models = request.app.state.store.list_models()
    return MetricsOut(models=[ModelOut(**model) for model in models])


@router.post("/admin/refresh", response_model=RefreshSummary)
def admin_refresh(
    request: Request,
    body: RefreshRequest | None = None,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> RefreshSummary:
    expected = os.environ.get("MOVIE_REC_ADMIN_TOKEN")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="admin token not configured: set MOVIE_REC_ADMIN_TOKEN",
        )
    if x_admin_token is None or x_admin_token != expected:
        raise HTTPException(status_code=401, detail="invalid admin token")
    k = body.k if body is not None else 10
    model_name = body.model_name if body is not None else "hybrid"
    data_dir = os.environ.get("MOVIE_REC_DATA_DIR", DEFAULT_DATA_DIR)
    from rec.factory import build_default

    # store.update появляется параллельной волной: импорт отложен до вызова,
    # чтобы отсутствие модуля не влияло на остальное приложение.
    refresh = importlib.import_module("store.update").refresh
    result = refresh(request.app.state.store, data_dir, build_default, model_name, k)
    return RefreshSummary(
        status="ok",
        model_name=model_name,
        k=k,
        result=result if isinstance(result, dict) else None,
    )


# --- Сборка приложения ------------------------------------------------------


def create_app(store_path: str | None = None, model: str = "hybrid") -> FastAPI:
    """Создаёт FastAPI-приложение.

    Args:
        store_path: путь к SQLite-БД; None → env MOVIE_REC_DB, затем
            data/movie_rec.db. Схема создаётся Store при старте.
        model: имя модели для выдачи рекомендаций (default "hybrid").

    Returns:
        Настроенное приложение (роутер смонтирован, Store в app.state).
    """
    from store.db import Store

    db_path = store_path or os.environ.get("MOVIE_REC_DB", DEFAULT_DB_PATH)
    app = FastAPI(title="Movie Recommender API", version="0.1.0")
    app.state.store = Store(db_path)
    app.state.db_path = db_path
    app.state.model = model
    app.include_router(router)
    return app
