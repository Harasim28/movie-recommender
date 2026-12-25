#!/usr/bin/env python3
"""Сбор карточек витрины из TMDB через tor.

Читает ml-latest-small (ratings/links/movies), берёт top-N по числу оценок,
тянет с TMDB (ru-RU) описание, длительность, жанры, ключевые слова, постер.

Запуск:
  python3 scripts/harvest_catalog.py --limit 5      # проба
  python3 scripts/harvest_catalog.py --limit 1500   # полный прогон
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import pathlib
import subprocess
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = pathlib.Path(__file__).resolve().parent.parent
ML = ROOT / 'data' / 'ml-latest-small'
OUT = ROOT / 'data' / 'catalog_harvest.jsonl'
POSTERS = ROOT / 'web' / 'public' / 'posters'
PROXY = os.environ.get('TMDB_PROXY', 'socks5h://127.0.0.1:9050')
LOCK = threading.Lock()
log = logging.getLogger('harvest')


def tmdb_key() -> str:
    try:
        env = (ROOT / 'web' / '.env').read_text()
    except OSError as exc:
        raise SystemExit(f'нет web/.env: {exc}') from exc
    for line in env.splitlines():
        if line.startswith('TMDB_API_KEY='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('нет TMDB_API_KEY в web/.env')


KEY = tmdb_key()


def curl(args: list[str], timeout: int = 45) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug('curl: %s', exc)
        return None


def get_json(path: str) -> dict | None:
    sep = '&' if '?' in path else '?'
    url = f'https://api.themoviedb.org/3{path}{sep}api_key={KEY}'
    args = ['curl', '-sS', '--max-time', '25', '--compressed']
    if PROXY:
        args += ['--proxy', PROXY]
    args.append(url)
    for attempt in range(1, 6):
        proc = curl(args)
        out = proc.stdout if proc else ''
        if proc and out.strip().startswith('{'):
            try:
                data = json.loads(out)
            except json.JSONDecodeError:
                data = None
            if data and 'status_code' not in data:
                return data
            if data and data.get('status_code') == 25:
                time.sleep(min(8, 2 ** attempt))  # 429: притормозить
                log.debug('json %s: 429, пауза', path)
                continue
        time.sleep(min(6, attempt))
        log.debug('json %s: попытка %d не удалась', path, attempt)
    return None


def get_poster(tmdb_id: int, path: str) -> str | None:
    dest = POSTERS / f'tm-{tmdb_id}.jpg'
    if dest.exists() and dest.stat().st_size > 2000:
        return dest.name
    args = ['curl', '-sS', '--max-time', '30', '-o', str(dest)]
    if PROXY:
        args += ['--proxy', PROXY]
    args.append(f'https://image.tmdb.org/t/p/w342{path}')
    for attempt in range(1, 6):
        if curl(args) and dest.exists() and dest.stat().st_size > 2000:
            return dest.name
        time.sleep(min(6, attempt))
        log.debug('постер %s: попытка %d не удалась', tmdb_id, attempt)
    dest.unlink(missing_ok=True)
    return None


def rows_of(path: pathlib.Path) -> list[list[str]]:
    try:
        with open(path, newline='') as f:
            next(f)
            return list(csv.reader(f))
    except OSError as exc:
        raise SystemExit(f'нет файла {path}: {exc}') from exc


def load_ml() -> dict[int, dict]:
    counts: dict[int, list] = {}
    for row in rows_of(ML / 'ratings.csv'):
        mid, rating = int(row[1]), float(row[2])
        c = counts.setdefault(mid, [0, 0.0])
        c[0] += 1
        c[1] += rating
    tmdb: dict[int, int] = {}
    for r in rows_of(ML / 'links.csv'):
        if r[2]:
            tmdb[int(r[0])] = int(r[2])
    titles: dict[int, tuple[str, str]] = {}
    for r in rows_of(ML / 'movies.csv'):
        titles[int(r[0])] = (r[1], r[2])

    rows: dict[int, dict] = {}
    for mid, (n, total) in counts.items():
        if mid not in tmdb:
            continue
        raw_title, genres = titles.get(mid, ('', ''))
        parts = raw_title.rsplit(' (', 1)
        name = parts[0] if len(parts) == 2 else raw_title
        tail = parts[1].rstrip(')') if len(parts) == 2 else ''
        year = int(tail) if tail.isdigit() else 0
        rows[mid] = {
            'movieId': mid,
            'tmdbId': tmdb[mid],
            'mlTitle': name,
            'mlGenres': [g for g in genres.split('|') if g and g != '(no genres listed)'],
            'mlYear': year,
            'mlVotes': n,
            'mlRating': round(total / n, 2) if n else 0.0,
        }
    return rows


def fetch(row: dict) -> dict | None:
    tid = row['tmdbId']
    detail = get_json(f'/movie/{tid}?language=ru-RU')
    if not detail:
        return None
    keywords: list[str] = []
    kw = get_json(f'/movie/{tid}/keywords')
    if kw:
        keywords = [k.get('name', '') for k in kw.get('keywords', []) if k.get('name')][:12]
    poster = None
    if detail.get('poster_path'):
        poster = get_poster(tid, detail['poster_path'])
    coll = detail.get('belongs_to_collection') or {}
    release = detail.get('release_date') or ''
    year = int(release[:4]) if release[:4].isdigit() else row['mlYear']
    return {
        **row,
        'title': detail.get('title') or row['mlTitle'],
        'originalTitle': detail.get('original_title') or '',
        'year': year,
        'overview': (detail.get('overview') or '').strip(),
        'runtime': detail.get('runtime') or 0,
        'genresEn': [g.get('name', '') for g in detail.get('genres', []) if g.get('name')],
        'keywordsEn': keywords,
        'tmdbRating': round(float(detail.get('vote_average') or 0), 1),
        'tmdbVotes': detail.get('vote_count') or 0,
        'poster': poster,
        'collection': {'id': coll.get('id'), 'name': coll.get('name')} if coll.get('id') else None,
    }


def load_done() -> set[int]:
    if not OUT.exists():
        return set()
    done: set[int] = set()
    for line in OUT.read_text().splitlines():
        try:
            done.add(int(json.loads(line)['movieId']))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=1500)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--since', type=int, default=0, help='смещение в выборке')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format='%(message)s')

    POSTERS.mkdir(parents=True, exist_ok=True)
    ordered = sorted(load_ml().values(), key=lambda r: -r['mlVotes'])[args.since:args.since + args.limit]
    done = load_done()
    todo = [r for r in ordered if r['movieId'] not in done]
    log.info('выбрано %d, уже собрано %d, к сбору %d', len(ordered), len(done & {r['movieId'] for r in ordered}), len(todo))

    ok = fail = 0
    try:
        with open(OUT, 'a') as out, ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(fetch, r): r for r in todo}
            for i, fut in enumerate(as_completed(futures), 1):
                try:
                    data = fut.result()
                except Exception as exc:  # noqa: BLE001 — один тайтл не должен рушить прогон
                    log.debug('ошибка на %s: %s', futures[fut].get('tmdbId'), exc)
                    data = None
                if data:
                    with LOCK:
                        out.write(json.dumps(data, ensure_ascii=False) + '\n')
                        out.flush()
                    ok += 1
                else:
                    fail += 1
                if i % 50 == 0 or i == len(todo):
                    log.info('  %d/%d ок=%d промах=%d', i, len(todo), ok, fail)
    except OSError as exc:
        raise SystemExit(f'не открыть {OUT}: {exc}') from exc
    log.info('готово: ок=%d, промах=%d, файл %s', ok, fail, OUT)


if __name__ == '__main__':
    sys.exit(main())
