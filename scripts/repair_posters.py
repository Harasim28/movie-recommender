#!/usr/bin/env python3
"""Дозагрузка постеров для записей витрины без картинки.

Читает data/catalog_harvest.jsonl, для строк с пустым poster снова спрашивает
TMDB (poster_path), скачивает w342 в web/public/posters и обновляет JSONL.
Без --apply только печатает план.

Запуск: python3 scripts/repair_posters.py [--apply]
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
HARVEST = ROOT / 'data' / 'catalog_harvest.jsonl'
POSTERS = ROOT / 'web' / 'public' / 'posters'
PROXY = os.environ.get('TMDB_PROXY', 'http://127.0.0.1:10821')


def env_key() -> str:
    env = ROOT / 'web' / '.env'
    for line in env.read_text().splitlines():
        if line.startswith('TMDB_API_KEY='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('TMDB_API_KEY не найден в web/.env')


def curl(url: str, dest: pathlib.Path | None = None) -> bytes:
    cmd = ['curl', '-sS', '-m', '30', '--proxy', PROXY, url]
    if dest:
        cmd += ['-o', str(dest)]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        return b''
    return proc.stdout


def main() -> None:
    apply = '--apply' in sys.argv
    key = env_key()
    rows = []
    for line in HARVEST.read_text().splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(f'битый JSON: {exc}') from exc

    todo = [r for r in rows if not r['poster']]
    print(f'строк: {len(rows)}, без постера: {len(todo)}, режим: {"apply" if apply else "dry-run"}')
    fixed = 0
    for row in todo:
        tid = row['tmdbId']
        detail = {}
        for attempt in range(1, 4):
            raw = curl(f'https://api.themoviedb.org/3/movie/{tid}?language=ru-RU&api_key={key}')
            try:
                detail = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                detail = {}
            if detail:
                break
            time.sleep(2 * attempt)
        path = detail.get('poster_path')
        if not path:
            print(f'  tm{tid}: у TMDB нет постера')
            continue
        name = f'tm-{tid}.jpg'
        dest = POSTERS / name
        if apply:
            curl(f'https://image.tmdb.org/t/p/w342{path}', dest)
            if dest.exists() and dest.stat().st_size > 2000:
                row['poster'] = name
                fixed += 1
            else:
                print(f'  tm{tid}: скачивание не удалось')
                continue
        else:
            print(f'  tm{tid}: есть {path}')
        time.sleep(0.2)

    if apply and fixed:
        tmp = HARVEST.with_suffix('.jsonl.tmp')
        with tmp.open('w', encoding='utf-8') as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, HARVEST)
    print('исправлено:', fixed)


if __name__ == '__main__':
    main()
