"""SQLite-хранилище: оценки, айтемы, рекомендации, реестр моделей.

Схема создаётся идемпотентно (CREATE TABLE IF NOT EXISTS), WAL-режим,
все запросы параметризованы. Оценки/айтемы/рекомендации пишутся через
INSERT OR REPLACE — повторный upsert не дублирует строки.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

# Порядок колонок ratings в БД и в rec.data.COLS совпадает.
RATING_COLS = ["user_id", "item_id", "rating", "timestamp"]

_YEAR_RE = re.compile(r"\((\d{4})\)\s*$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _year_from_title(title: str) -> int | None:
    """Год из суффикса title вида 'Toy Story (1995)'."""
    match = _YEAR_RE.search(title)
    return int(match.group(1)) if match else None


class Store:
    """SQLite-хранилище рекомендательной системы.

    Args:
        path: путь к файлу БД (родительские каталоги создаются при
            необходимости).
    """

    def __init__(self, path: str | Path = "data/movie_rec.db") -> None:
        self.path = str(path)
        parent = Path(self.path).parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, created_at TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS items (item_id INTEGER PRIMARY KEY, title TEXT, genres TEXT, year INTEGER)")
            conn.execute("CREATE TABLE IF NOT EXISTS ratings (user_id INTEGER, item_id INTEGER, rating REAL, timestamp INTEGER, PRIMARY KEY (user_id, item_id))")
            conn.execute("CREATE TABLE IF NOT EXISTS recommendations (user_id INTEGER, item_id INTEGER, score REAL, rank INTEGER, model TEXT, created_at TEXT, PRIMARY KEY (user_id, model, rank))")
            conn.execute("CREATE TABLE IF NOT EXISTS models (name TEXT PRIMARY KEY, params_json TEXT, metrics_json TEXT, trained_at TEXT)")
            conn.commit()
        finally:
            conn.close()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def upsert_ratings(self, df: pd.DataFrame) -> None:
        """INSERT OR REPLACE оценок; новых пользователей — в users."""
        now = _now()
        rows = [
            (int(r.user_id), int(r.item_id), float(r.rating), int(r.timestamp))
            for r in df.loc[:, RATING_COLS].itertuples(index=False)
        ]
        users = sorted({row[0] for row in rows})
        with self._connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO ratings (user_id, item_id, rating, timestamp) VALUES (?, ?, ?, ?)", rows)
            conn.executemany("INSERT OR IGNORE INTO users (user_id, created_at) VALUES (?, ?)", [(u, now) for u in users])

    def upsert_items(self, df: pd.DataFrame) -> None:
        """INSERT OR REPLACE айтемов; year из колонки 'year' или из title '(YYYY)'."""
        cols = ["item_id", "title", "genres"]
        has_year = "year" in df.columns
        if has_year:
            cols.append("year")
        rows: list[tuple[int, str, str, int | None]] = []
        for r in df.loc[:, cols].itertuples(index=False):
            title = str(r.title)
            if has_year:
                raw_year = getattr(r, "year", None)
                year = None if raw_year is None or pd.isna(raw_year) else int(raw_year)
            else:
                year = _year_from_title(title)
            rows.append((int(r.item_id), title, str(r.genres), year))
        with self._connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO items (item_id, title, genres, year) VALUES (?, ?, ?, ?)", rows)

    def get_ratings(self, user_id: int | None = None) -> pd.DataFrame:
        """Оценки всех пользователей или одного, колонки RATING_COLS."""
        with self._connect() as conn:
            if user_id is None:
                cur = conn.execute("SELECT user_id, item_id, rating, timestamp FROM ratings ORDER BY user_id, item_id")
                rows = cur.fetchall()
            else:
                cur = conn.execute("SELECT user_id, item_id, rating, timestamp FROM ratings WHERE user_id = ? ORDER BY user_id, item_id", (user_id,))
                rows = cur.fetchall()
        return pd.DataFrame.from_records(rows, columns=RATING_COLS)

    def get_user_rating_count(self, user_id: int) -> int:
        """Число оценок пользователя."""
        with self._connect() as conn:
            cur = conn.execute("SELECT COUNT(*) FROM ratings WHERE user_id = ?", (user_id,))
            (count,) = cur.fetchone()
        return int(count)

    def save_recommendations(
        self,
        user_id: int,
        items: list[tuple[int, float]],
        model: str,
    ) -> None:
        """Заменяет top-N пользователя для модели (rank = 1..N по порядку)."""
        now = _now()
        rows = [
            (user_id, int(item_id), float(score), rank, model, now)
            for rank, (item_id, score) in enumerate(items, start=1)
        ]
        with self._connect() as conn:
            conn.execute("DELETE FROM recommendations WHERE user_id = ? AND model = ?", (user_id, model))
            conn.executemany("INSERT OR REPLACE INTO recommendations (user_id, item_id, score, rank, model, created_at) VALUES (?, ?, ?, ?, ?, ?)", rows)

    def get_recommendations(
        self,
        user_id: int,
        model: str | None = None,
    ) -> list[dict]:
        """Рекомендации пользователя по возрастанию rank (dict-строки)."""
        with self._connect() as conn:
            if model is None:
                cur = conn.execute("SELECT user_id, item_id, score, rank, model, created_at FROM recommendations WHERE user_id = ? ORDER BY rank", (user_id,))
                rows = cur.fetchall()
            else:
                cur = conn.execute("SELECT user_id, item_id, score, rank, model, created_at FROM recommendations WHERE user_id = ? AND model = ? ORDER BY rank", (user_id, model))
                rows = cur.fetchall()
        keys = ["user_id", "item_id", "score", "rank", "model", "created_at"]
        return [dict(zip(keys, row, strict=True)) for row in rows]

    def clear_recommendations(
        self,
        user_id: int | None = None,
        model: str | None = None,
    ) -> None:
        """Удаляет рекомендации: все, по пользователю и/или по модели."""
        with self._connect() as conn:
            if user_id is not None and model is not None:
                conn.execute("DELETE FROM recommendations WHERE user_id = ? AND model = ?", (user_id, model))
            elif user_id is not None:
                conn.execute("DELETE FROM recommendations WHERE user_id = ?", (user_id,))
            elif model is not None:
                conn.execute("DELETE FROM recommendations WHERE model = ?", (model,))
            else:
                conn.execute("DELETE FROM recommendations")

    def register_model(
        self,
        name: str,
        params: dict,
        metrics: dict | None = None,
    ) -> None:
        """Регистрирует/обновляет модель в реестре (INSERT OR REPLACE)."""
        params_json = json.dumps(params, ensure_ascii=False, sort_keys=True)
        metrics_json = (
            json.dumps(metrics, ensure_ascii=False, sort_keys=True)
            if metrics is not None
            else None
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO models (name, params_json, metrics_json, trained_at) VALUES (?, ?, ?, ?)",
                (name, params_json, metrics_json, _now()),
            )

    def get_model(self, name: str) -> dict | None:
        """Модель из реестра или None, если не зарегистрирована."""
        with self._connect() as conn:
            cur = conn.execute("SELECT name, params_json, metrics_json, trained_at FROM models WHERE name = ?", (name,))
            row = cur.fetchone()
        if row is None:
            return None
        return _model_row_to_dict(row)

    def list_models(self) -> list[dict]:
        """Все зарегистрированные модели (по алфавиту имён)."""
        with self._connect() as conn:
            cur = conn.execute("SELECT name, params_json, metrics_json, trained_at FROM models ORDER BY name")
            rows = cur.fetchall()
        return [_model_row_to_dict(row) for row in rows]


def _model_row_to_dict(row: tuple) -> dict:
    """(name, params_json, metrics_json, trained_at) -> dict."""
    return {
        "name": row[0],
        "params": json.loads(row[1]) if row[1] else {},
        "metrics": json.loads(row[2]) if row[2] else None,
        "trained_at": row[3],
    }
