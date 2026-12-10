#!/usr/bin/env python3
"""Сопоставление каталога фронта (KinoVector) с MovieLens по названию и году.

Читает `app/data/catalog.ts` из Nuxt-репозитория и `data/ml-latest-small/movies.csv`,
пишет JSON `{ "<id фронта>": <movieId> }` плюс список несопоставленных.

Использование:
    python scripts/build_catalog_map.py \
        --catalog ../nuxt-cinema/app/data/catalog.ts \
        --movies data/ml-latest-small/movies.csv \
        --out ../nuxt-cinema/app/data/catalog-map.json
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from pathlib import Path

# Артикли, которые MovieLens переносит в конец названия: "Matrix, The (1999)".
# Цифры в названиях: MovieLens пишет «Se7en», фронт — «Seven».
_DIGIT_WORDS = {
    "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six",
    "7": "seven", "8": "eight", "9": "nine", "10": "ten", "11": "eleven",
    "12": "twelve", "13": "thirteen", "20": "twenty", "21": "twentyone",
    "100": "hundred", "2": "two",
}

_ARTICLES = ("the", "a", "an", "le", "la", "les", "il", "der", "die", "das", "el", "los")

_FIELD_RE = {
    "id": re.compile(r"id:\s*'([^']+)'"),
    "title": re.compile(r"\btitle:\s*'([^']*)'"),
    "enTitle": re.compile(r"enTitle:\s*'([^']*)'"),
    "year": re.compile(r"\byear:\s*(\d{4})"),
}


def normalize(text: str) -> str:
    """Нижний регистр, без диакритики и пунктуации, артикль в конце — как в MovieLens."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("&", " and ")
    text = re.sub(r"'", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    words = [_DIGIT_WORDS.get(w, w) for w in text.split()]
    # Артикль бывает и в начале, и в конце («Matrix, The») — сводим оба случая к одной форме.
    if len(words) > 1 and words[-1] in _ARTICLES:
        words = [words[-1], *words[:-1]]
    if len(words) > 1 and words[0] in _ARTICLES:
        words = words[1:]
    return " ".join(words)


def _variant(normalized: str) -> str:
    """Обратный артикль: 'matrix the' → 'the matrix' (MovieLens переносит артикль в конец)."""
    words = normalized.split()
    if len(words) > 1 and words[-1] in _ARTICLES:
        return " ".join([words[-1], *words[:-1]])
    return normalized


def parse_ml_title(raw: str) -> tuple[list[str], int | None]:
    """'Amelie (Fabuleux destin d'Amélie Poulain, Le) (2001)' → (['amelie', ...], 2001).

    Возвращает все варианты названия: основное, содержимое скобок (оригинальное
    название / a.k.a.) и оба с обратным артиклем — MovieLens хранит по-разному.
    """
    text = raw.strip()
    match = re.match(r"^(.*?)\s*\((\d{4})\)\s*$", text)
    year = int(match.group(2)) if match else None
    body = match.group(1) if match else text
    parts = [body]
    for inner in re.findall(r"\(([^)]*)\)", body):
        parts.append(re.sub(r"^a\.k\.a\.\s*", "", inner.strip()))
    parts.append(re.sub(r"\s*\([^)]*\)", "", body))
    variants = []
    for part in parts:
        normalized = normalize(part)
        if normalized:
            variants.extend([normalized, _variant(normalized)])
    return list(dict.fromkeys(variants)), year


def parse_catalog(path: Path) -> list[dict[str, object]]:
    """Вытаскивает записи каталога: id, title, enTitle, year."""
    entries: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("{"):
            continue
        entry: dict[str, object] = {}
        for name, regex in _FIELD_RE.items():
            found = regex.search(line)
            if found:
                entry[name] = int(found.group(1)) if name == "year" else found.group(1)
        if "id" in entry:
            entries.append(entry)
    return entries


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", type=Path, default=Path("../nuxt-cinema/app/data/catalog.ts"))
    ap.add_argument("--movies", type=Path, default=Path("data/ml-latest-small/movies.csv"))
    ap.add_argument("--out", type=Path, default=Path("../nuxt-cinema/app/data/catalog-map.json"))
    args = ap.parse_args()

    by_title_year: dict[tuple[str, int], int] = {}
    by_title: dict[str, list[tuple[int, int]]] = {}
    with args.movies.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            variants, year = parse_ml_title(row["title"])
            movie_id = int(row["movieId"])
            for title in variants:
                if year is not None:
                    by_title_year.setdefault((title, year), movie_id)
                by_title.setdefault(title, []).append((movie_id, year or 0))

    mapping: dict[str, int] = {}
    unmatched: list[str] = []
    for entry in parse_catalog(args.catalog):
        candidate_titles = [str(entry.get("enTitle") or ""), str(entry.get("title") or "")]
        year = entry.get("year")
        hit: int | None = None
        for raw_title in filter(None, candidate_titles):
            key = normalize(raw_title)
            if not key:
                continue
            if isinstance(year, int) and (key, year) in by_title_year:
                hit = by_title_year[(key, year)]
                break
            near = [mid for mid, my in by_title.get(key, []) if isinstance(year, int) and abs(my - year) <= 1]
            if near:
                hit = sorted(near)[0]
                break
        if hit is None:
            unmatched.append(str(entry["id"]))
        else:
            mapping[str(entry["id"])] = hit

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"items": mapping, "unmatched": unmatched}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    total = len(mapping) + len(unmatched)
    print(f"сопоставлено {len(mapping)}/{total}; не найдено: {', '.join(unmatched) or '—'}")
    print(f"файл: {args.out}")
    return 0 if mapping else 1


if __name__ == "__main__":
    raise SystemExit(main())
