#!/usr/bin/env python3
"""Проверка полноты витрины: постер, описание, рейтинг, год, жанры.

Читает web/app/data/catalog.gen.ts + web/app/data/posters.gen.ts, сверяет
с файлами постеров и печатает отчёт по дыркам. Код возврата 1, если есть дырки.

Запуск: python3 scripts/verify_catalog.py
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / 'web'
GEN = WEB / 'app' / 'data' / 'catalog.gen.ts'
GEN_POSTERS = WEB / 'app' / 'data' / 'posters.gen.ts'
PUBLIC = WEB / 'public'

ENTRY = re.compile(r"\{ id: '([^']+)'.*?year: (\d+).*?genres: \[([^\]]*)\].*?rating: ([0-9.]+).*?desc: '((?:[^'\\]|\\.)*)'")


def read(path: pathlib.Path) -> str:
    try:
        return path.read_text()
    except OSError as exc:
        raise SystemExit(f'нет файла {path}: {exc}') from exc


def main() -> None:
    text = read(GEN)
    poster_map = dict(re.findall(r"'([^']+)': '([^']+)'", read(GEN_POSTERS)))
    entries = ENTRY.findall(text)

    issues: dict[str, list[str]] = {
        'нет постера в карте': [],
        'файл постера отсутствует': [],
        'постер битый': [],
        'короткое описание': [],
        'нет жанров': [],
        'год вне диапазона': [],
        'нет рейтинга': [],
    }
    for item_id, year, genres, rating, desc in entries:
        path = poster_map.get(item_id)
        if not path:
            issues['нет постера в карте'].append(item_id)
        else:
            file = PUBLIC / path.lstrip('/')
            if not file.exists():
                issues['файл постера отсутствует'].append(item_id)
            elif file.stat().st_size < 2000:
                issues['постер битый'].append(item_id)
        if len(desc) < 60:
            issues['короткое описание'].append(item_id)
        if not genres.strip():
            issues['нет жанров'].append(item_id)
        if not 1900 <= int(year) <= 2030:
            issues['год вне диапазона'].append(item_id)
        if float(rating) <= 0:
            issues['нет рейтинга'].append(item_id)

    total = len(entries)
    print(f'записей в витрине (сгенерированных): {total}; постеров в карте: {len(poster_map)}')
    bad = 0
    for name, ids in issues.items():
        if ids:
            bad += len(ids)
            print(f'  {name}: {len(ids)} — {", ".join(ids[:8])}{" …" if len(ids) > 8 else ""}')
    print('ИТОГ:', 'чисто' if total and not bad else f'проблем {bad}')
    if not total or bad:
        sys.exit(1)


if __name__ == '__main__':
    main()
