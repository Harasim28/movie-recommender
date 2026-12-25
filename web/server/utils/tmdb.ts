import { execFile } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { promisify } from 'node:util'

// TMDB: русские карточки через language=ru-RU. Из этой сети api.themoviedb.org и
// image.tmdb.org доступны только через tor, поэтому все запросы идут через curl
// с --proxy (socks5h). Картинки отдаём своим роутом /api/poster и кэшируем на диске.
const run = promisify(execFile)

const CACHE_ROOT = join(homedir(), '.cache', 'kinovektor', 'tmdb')
const TTL_MS = 90 * 24 * 60 * 60 * 1000

export interface TmdbCard {
  tmdbId: number
  title: string
  originalTitle: string
  year: number | null
  overview: string
  posterPath: string | null
  voteAverage: number | null
  voteCount: number | null
  runtime: number | null
  genres: string[]
}

function proxyArgs(): string[] {
  const proxy = process.env.TMDB_PROXY ?? 'socks5h://127.0.0.1:9050'
  return proxy ? ['--proxy', proxy] : []
}

async function curl(url: string, timeoutSeconds: number, extra: string[] = []): Promise<string> {
  const { stdout } = await run(
    'curl',
    ['-sS', '--max-time', String(timeoutSeconds), '--compressed', ...proxyArgs(), ...extra, url],
    { maxBuffer: 16 * 1024 * 1024 }
  )
  return stdout
}

// Демо-режим без сети: TMDB выключен полностью, карточки живут на локальном каталоге.
const LOCAL_MODE = process.env.KINOVECTOR_MODE === 'local'

export function tmdbEnabled(): boolean {
  return !LOCAL_MODE && Boolean(process.env.TMDB_API_KEY)
}

export async function tmdbApi<T = Record<string, unknown>>(path: string, params: Record<string, string | number> = {}): Promise<T | null> {
  const key = process.env.TMDB_API_KEY ?? ''
  if (LOCAL_MODE || !key) return null
  const query = new URLSearchParams({ ...Object.fromEntries(Object.entries(params).map(([k, v]) => [k, String(v)])), api_key: key })
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const raw = await curl(`https://api.themoviedb.org/3${path}?${query}`, 20)
      const data = JSON.parse(raw) as T
      return data
    } catch {
      if (attempt === 1) return null
    }
  }
  return null
}

export async function tmdbSearch(title: string, year: number, kind: 'movie' | 'tv'): Promise<Record<string, unknown> | null> {
  const data = await tmdbApi<{ results?: Record<string, unknown>[] }>(`/search/${kind}`, { query: title, language: 'en-US', include_adult: 'false' })
  const candidates = data?.results ?? []
  return candidates
    .map(candidate => ({ candidate, candidateYear: Number(String(candidate.release_date ?? candidate.first_air_date ?? '').slice(0, 4)) }))
    .filter(({ candidateYear }) => candidateYear > 0 && Math.abs(candidateYear - year) <= 1)
    .sort((a, b) => Number(b.candidate.vote_count ?? 0) - Number(a.candidate.vote_count ?? 0))[0]?.candidate ?? candidates[0] ?? null
}

export async function tmdbMovie(tmdbId: number, language = 'ru-RU'): Promise<TmdbCard | null> {
  const key = process.env.TMDB_API_KEY ?? ''
  if (LOCAL_MODE || !key) return null

  const file = join(CACHE_ROOT, 'movies', `${tmdbId}-${language}.json`)
  if (existsSync(file)) {
    try {
      const cached = JSON.parse(readFileSync(file, 'utf-8')) as { savedAt: number, card: TmdbCard }
      if (Date.now() - cached.savedAt < TTL_MS) return cached.card
    } catch {
      // битый кэш — перезапросим
    }
  }

  const url = `https://api.themoviedb.org/3/movie/${tmdbId}?language=${language}&api_key=${encodeURIComponent(key)}`
  try {
    const raw = await curl(url, 20)
    const data = JSON.parse(raw) as Record<string, unknown>
    if (typeof data.id !== 'number') return null
    const card: TmdbCard = {
      tmdbId: data.id,
      title: String(data.title ?? ''),
      originalTitle: String(data.original_title ?? ''),
      year: typeof data.release_date === 'string' && data.release_date.length >= 4
        ? Number(data.release_date.slice(0, 4))
        : null,
      overview: String(data.overview ?? '').trim(),
      posterPath: typeof data.poster_path === 'string' ? data.poster_path : null,
      voteAverage: typeof data.vote_average === 'number' ? data.vote_average : null,
      voteCount: typeof data.vote_count === 'number' ? data.vote_count : null,
      runtime: typeof data.runtime === 'number' ? data.runtime : null,
      genres: Array.isArray(data.genres)
        ? data.genres.map(genre => String((genre as { name?: unknown }).name ?? '')).filter(Boolean)
        : []
    }
    mkdirSync(join(CACHE_ROOT, 'movies'), { recursive: true })
    const tmp = `${file}.tmp-${process.pid}`
    writeFileSync(tmp, JSON.stringify({ savedAt: Date.now(), card }))
    renameSync(tmp, file)
    return card
  } catch {
    return null
  }
}

/** Постер через наш прокси: браузер до image.tmdb.org не дотянется. */
export async function tmdbImage(path: string, size = 'w500'): Promise<Buffer | null> {
  if (!/^\/[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp)$/.test(path)) return null
  const safeSize = /^w(?:92|154|185|300|342|500|780)$|^original$/.test(size) ? size : 'w500'
  const file = join(CACHE_ROOT, 'images', safeSize, path.replace(/^\//, ''))
  if (existsSync(file)) return readFileSync(file)

  mkdirSync(join(CACHE_ROOT, 'images', safeSize), { recursive: true })
  const tmp = `${file}.tmp-${process.pid}`
  try {
    await run(
      'curl',
      ['-sS', '--max-time', '25', ...proxyArgs(), '-o', tmp, `https://image.tmdb.org/t/p/${safeSize}${path}`],
      { maxBuffer: 16 * 1024 * 1024 }
    )
  } catch {
    return null
  }
  if (!existsSync(tmp)) return null
  const data = readFileSync(tmp)
  if (data.length < 1000) return null
  renameSync(tmp, file)
  return data
}
