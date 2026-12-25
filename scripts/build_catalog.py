#!/usr/bin/env python3
"""Сборка витрины из data/catalog_harvest.jsonl в TS-данные фронта.

Пишет:
  web/app/data/catalog.gen.ts  — GEN_CATALOG: Title[]
  web/app/data/posters.gen.ts  — GEN_POSTERS: Record<string, string>

Запуск: python3 scripts/build_catalog.py [--min-overview 120] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / 'web'
HARVEST = ROOT / 'data' / 'catalog_harvest.jsonl'
KW_DICT = ROOT / 'scripts' / 'keyword_ru.json'
OUT_CATALOG = WEB / 'app' / 'data' / 'catalog.gen.ts'
OUT_POSTERS = WEB / 'app' / 'data' / 'posters.gen.ts'

# жанры TMDB (ru) → жанры витрины
GENRE_MAP = {
    'боевик': 'боевик',
    'приключения': 'приключения',
    'анимация': 'анимация',
    'комедия': 'комедия',
    'криминал': 'криминал',
    'драма': 'драма',
    'фэнтези': 'фэнтези',
    'история': 'исторический',
    'исторический': 'исторический',
    'ужасы': 'ужасы',
    'музыка': 'музыка',
    'мюзикл': 'мюзикл',
    'мелодрама': 'мелодрама',
    'фантастика': 'фантастика',
    'триллер': 'триллер',
    'военный': 'военный',
    'вестерн': 'вестерн',
    'детектив': 'детектив',
    'нуар': 'нуар',
}
MOOD_BY_GENRE = {
    'триллер': ['напряжённое'],
    'ужасы': ['напряжённое'],
    'криминал': ['напряжённое'],
    'военный': ['напряжённое'],
    'боевик': ['приключенческое'],
    'приключения': ['приключенческое'],
    'фантастика': ['умное'],
    'детектив': ['умное'],
    'драма': ['умное'],
    'исторический': ['умное'],
    'комедия': ['уютное'],
    'анимация': ['уютное'],
    'мелодрама': ['романтичное'],
}

STOP_OVERVIEW = re.compile(r'(?<=[.!?])\s+')


def read_text(path: pathlib.Path) -> str:
    try:
        return path.read_text()
    except OSError as exc:
        raise SystemExit(f'нет файла {path}: {exc}') from exc


def read_json(path: pathlib.Path) -> dict:
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise SystemExit(f'битый JSON в {path}: {exc}') from exc


def short_desc(text: str, limit: int = 230) -> str:
    """Обрезает описание по границе предложения, добивая до предела словами."""
    text = ' '.join(text.split())
    if len(text) <= limit:
        return text
    out = ''
    for sentence in STOP_OVERVIEW.split(text):
        candidate = f'{out} {sentence}'.strip()
        if len(candidate) <= limit:
            out = candidate
            continue
        if not out:
            out = sentence[:limit].rsplit(' ', 1)[0]
        elif len(out) < limit * 0.7:
            cut = limit - len(out) - 1
            if cut > 20:
                out = f'{out} {sentence[:cut].rsplit(" ", 1)[0]}'.strip()
        break
    return f'{out.rstrip(" .,;:—-")}…'


def js_str(value: str) -> str:
    return "'" + value.replace('\\', '\\\\').replace("'", "\\'") + "'"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--min-overview', type=int, default=100)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    if not HARVEST.exists():
        raise SystemExit(f'нет {HARVEST}')
    curated = read_json(WEB / 'app' / 'data' / 'catalog-map.json')['items']
    taken = set(curated.values())

    kw_map: dict[str, str] = {}
    if KW_DICT.exists():
        kw_map = {k.lower(): v for k, v in read_json(KW_DICT).items()}

    rows = []
    for num, line in enumerate(read_text(HARVEST).splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f'{HARVEST}:{num}: битый JSON: {exc}') from exc
    rows.sort(key=lambda r: -r['mlVotes'])

    entries: list[str] = []
    posters: dict[str, str] = {}
    skipped = {'дубль витрины': 0, 'нет постера': 0, 'короткое описание': 0, 'нет описания': 0}

    for r in rows:
        if r['movieId'] in taken:
            skipped['дубль витрины'] += 1
            continue
        if not r['poster']:
            skipped['нет постера'] += 1
            continue
        overview = (r['overview'] or '').strip()
        if not overview:
            skipped['нет описания'] += 1
            continue
        if len(overview) < args.min_overview:
            skipped['короткое описание'] += 1
            continue

        genres = []
        for g in r['genresEn']:
            mapped = GENRE_MAP.get(g.strip().lower())
            if mapped and mapped not in genres:
                genres.append(mapped)
        if not genres:
            genres = ['драма']

        moods: list[str] = []
        for g in genres:
            for m in MOOD_BY_GENRE.get(g, []):
                if m not in moods:
                    moods.append(m)
        moods = moods[:2]

        keywords = []
        for kw in r['keywordsEn']:
            ru = kw_map.get(kw.strip().lower())
            if ru and ru not in keywords:
                keywords.append(ru)
        keywords = keywords[:5]

        rating = float(r.get('tmdbRating') or 0) or round(float(r.get('mlRating') or 0) * 2, 1)
        if not rating:
            continue
        title = (r['title'] or r['mlTitle']).strip()
        item_id = f"tm{r['tmdbId']}"
        parts = [
            "  { id: '%s'" % item_id,
            "title: '%s'" % title,
            f"enTitle: {js_str(r['originalTitle'])}",
            "type: 'фильм'",
            'year: %d' % int(r['year'] or 0),
            'genres: [%s]' % ', '.join(js_str(g) for g in genres),
            'moods: [%s]' % ', '.join(js_str(m) for m in moods),
            'keywords: [%s]' % ', '.join(js_str(k) for k in keywords),
            'rating: %g' % rating,
            'desc: %s' % js_str(short_desc(overview)),
        ]
        entries.append(', '.join(parts) + ' },')
        posters[item_id] = f"/posters/{r['poster']}"

    print(f'строк в сборе: {len(rows)}; в витрину: {len(entries)}; пропуски: {skipped}')
    print(f'ключевых слов в словаре: {len(kw_map)}')
    if args.dry_run:
        print(entries[0] if entries else '')
        return

    OUT_CATALOG.write_text(
        '// Сгенерировано scripts/build_catalog.py из data/catalog_harvest.jsonl\n'
        "import type { Title } from './catalog'\n\n"
        'export const GEN_CATALOG: Title[] = [\n' + '\n'.join(entries) + '\n]\n'
    )
    OUT_POSTERS.write_text(
        '// Сгенерировано scripts/build_catalog.py\n'
        'export const GEN_POSTERS: Record<string, string> = {\n'
        + '\n'.join(f"  '{k}': '{v}'," for k, v in posters.items())
        + '\n}\n'
    )
    print(f'записал {OUT_CATALOG.name} и {OUT_POSTERS.name}')


if __name__ == '__main__':
    sys.exit(main())
