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
from typing import Any, Literal

from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

DEFAULT_DB_PATH = "data/movie_rec.db"
DEFAULT_DATA_DIR = "data/ml-latest-small"

# Совпадает с порядком колонок ratings в store.db / rec.data.COLS.
_RATING_COLS = ["user_id", "item_id", "rating", "timestamp"]


# --- Pydantic-модели ответов/запросов -------------------------------------


class ProfileIn(BaseModel):
    liked_item_ids: list[int] = Field(..., min_length=1, max_length=20)
    k: int = Field(9, ge=1, le=50)
    exclude_item_ids: list[int] = Field(default_factory=list)
    # Ограничить выдачу своим каталогом (фронт передаёт сопоставленные id).
    candidate_item_ids: list[int] = Field(default_factory=list)


class ProfileItemOut(BaseModel):
    item_id: int
    score: float
    title: str | None = None
    year: int | None = None
    genres: str | None = None


class ProfileOut(BaseModel):
    k: int
    items: list[ProfileItemOut]


class ItemOut(BaseModel):
    item_id: int
    title: str | None = None
    genres: str | None = None
    year: int | None = None
    rating: float | None = None
    rating_count: int | None = None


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


_ITEM_COLUMNS = """item_id, title, genres, year,
    (SELECT AVG(r.rating) FROM ratings r WHERE r.item_id = items.item_id) AS rating,
    (SELECT COUNT(*) FROM ratings r WHERE r.item_id = items.item_id) AS rating_count"""


def _fetch_item(db_path: str, item_id: int) -> dict[str, Any] | None:
    with closing(_connect(db_path)) as conn:
        row = conn.execute(
            f"SELECT {_ITEM_COLUMNS} FROM items WHERE item_id = ?",
            (item_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def _content_engine(request: Request) -> Any:
    """Лениво строит контентную модель по каталогу items и кеширует в app.state."""
    engine = getattr(request.app.state, "content_engine", None)
    if engine is not None:
        return engine
    import pandas as pd

    from rec.content import ContentBasedRecommender

    with closing(_connect(request.app.state.db_path)) as conn:
        rows = conn.execute("SELECT item_id, title, genres FROM items").fetchall()
    items = pd.DataFrame([dict(row) for row in rows], columns=["item_id", "title", "genres"])
    # Для «похожих на лайкнутое» год только вредит: фильм 1999 года тянул бы к себе
    # все фильмы того же года, а не того же жанра. Поэтому профиль — только жанры.
    engine = ContentBasedRecommender(use_year=False).fit(pd.DataFrame(columns=_RATING_COLS), items)
    request.app.state.content_engine = engine
    return engine


def _popularity(request: Request) -> dict[int, int]:
    """Сколько оценок у каждого фильма — тай-брейк для контентной выдачи."""
    cached = getattr(request.app.state, "popularity", None)
    if cached is not None:
        return cached
    with closing(_connect(request.app.state.db_path)) as conn:
        rows = conn.execute("SELECT item_id, COUNT(*) AS cnt FROM ratings GROUP BY item_id").fetchall()
    popularity = {int(row["item_id"]): int(row["cnt"]) for row in rows}
    request.app.state.popularity = popularity
    return popularity


def _search_items(
    db_path: str,
    query: str,
    limit: int,
    genre: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    min_rating: float | None = None,
    order: str = "item_id",
) -> list[dict[str, Any]]:
    """Поиск по каталогу фильмов с фильтрами (используется и чат-ботом).

    `order`: `item_id` (стабильно) или `popularity` (по числу оценок) —
    для «что посмотреть популярное про X» популярность важнее алфавита.
    """
    pattern = f"%{_escape_like(query)}%"
    where = ["title LIKE ? ESCAPE '\\'"]
    params: list[Any] = [pattern]
    if genre:
        where.append("genres LIKE ? ESCAPE '\\'")
        params.append(f"%{_escape_like(genre)}%")
    if year_from is not None:
        where.append("year >= ?")
        params.append(int(year_from))
    if year_to is not None:
        where.append("year <= ?")
        params.append(int(year_to))
    if min_rating is not None:
        where.append(
            "COALESCE((SELECT AVG(r.rating) FROM ratings r WHERE r.item_id = items.item_id), 0) >= ?"
        )
        params.append(float(min_rating))
    order_sql = (
        "(SELECT COUNT(*) FROM ratings r WHERE r.item_id = items.item_id) DESC, item_id"
        if order == "popularity"
        else "item_id"
    )
    params.append(limit)
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(
            f"SELECT {_ITEM_COLUMNS} FROM items"
            f" WHERE {' AND '.join(where)} ORDER BY {order_sql} LIMIT ?",
            params,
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


@router.post("/recommend/by-profile", response_model=ProfileOut)
def recommend_by_profile(payload: ProfileIn, request: Request) -> ProfileOut:
    """Рекомендации по профилю вкусов: лайкнутые фильмы → близкие по контенту."""
    db_path = request.app.state.db_path
    engine = _content_engine(request)
    pairs = engine.similar_items(
        payload.liked_item_ids,
        k=payload.k,
        exclude_item_ids=payload.exclude_item_ids,
        allowed_item_ids=payload.candidate_item_ids or None,
    )
    if not pairs:
        raise HTTPException(
            status_code=400,
            detail="ни один liked_item_ids не найден в каталоге",
        )
    popularity = _popularity(request)
    # Одинаковый контентный скор (жанры+год) — сортируем по числу оценок, чтобы
    # в выдаче не всплывали малоизвестные фильмы с тем же набором жанров.
    pairs = sorted(pairs, key=lambda pair: (-pair[1], -popularity.get(pair[0], 0), pair[0]))[: payload.k]
    items: list[ProfileItemOut] = []
    for item_id, score in pairs:
        meta = _fetch_item(db_path, item_id) or {}
        items.append(
            ProfileItemOut(
                item_id=item_id,
                score=score,
                title=meta.get("title"),
                year=meta.get("year"),
                genres=meta.get("genres"),
            )
        )
    return ProfileOut(k=payload.k, items=items)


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
    genre: str | None = None,
    year_from: int | None = Query(default=None, ge=1900, le=2100),
    year_to: int | None = Query(default=None, ge=1900, le=2100),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    order: Literal["item_id", "popularity"] = "item_id",
) -> ItemSearchOut:
    items = _search_items(
        request.app.state.db_path,
        query,
        limit,
        genre=genre,
        year_from=year_from,
        year_to=year_to,
        min_rating=min_rating,
        order=order,
    )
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
