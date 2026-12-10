import { execFile } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { promisify } from 'node:util'

// ПоискКино (api.poiskkino.dev, экс kinopoisk.dev): русские названия и описания,
// постеры Кинопоиска. Работает напрямую из этой сети — прокси не нужен.
// Постеры отдаёт CDN Кинопоиска (st.kp.yandex.net) тоже напрямую.
const run = promisify(execFile)

const CACHE_ROOT = join(homedir(), '.cache', 'kinovektor', 'poiskkino')
const TTL_MS = 30 * 24 * 60 * 60 * 1000

export interface MovieCard {
  itemId: number
  kpId: number | null
  title: string
  originalTitle: string
  year: number | null
  overview: string
  posterUrl: string | null
  rating: number | null
  ratingCount: number | null
  genres: string[]
  runtime: number | null
  countries: string[]
}

interface PoiskkinoDoc {
  id?: number
  name?: string | null
  alternativeName?: string | null
  description?: string | null
  year?: number | null
  rating?: { kp?: number | null, imdb?: number | null }
  votes?: { kp?: number | null }
  genres?: { name?: string | null }[]
  countries?: { name?: string | null }[]
  movieLength?: number | null
  poster?: { url?: string | null, previewUrl?: string | null } | null
}

function posterFallback(kpId: number | null): string | null {
  return kpId ? `https://st.kp.yandex.net/images/film_iphone/iphone360_${kpId}.jpg` : null
}

export function normalizeCard(itemId: number, doc: PoiskkinoDoc): MovieCard {
  const kpId = typeof doc.id === 'number' ? doc.id : null
  const kpRating = typeof doc.rating?.kp === 'number' ? doc.rating.kp : null
  const imdbRating = typeof doc.rating?.imdb === 'number' ? doc.rating.imdb : null
  return {
    itemId,
    kpId,
    title: doc.name || doc.alternativeName || '',
    originalTitle: doc.alternativeName || doc.name || '',
    year: typeof doc.year === 'number' ? doc.year : null,
    overview: (doc.description || '').trim(),
    posterUrl: doc.poster?.previewUrl || doc.poster?.url || posterFallback(kpId),
    rating: kpRating ?? imdbRating,
    ratingCount: typeof doc.votes?.kp === 'number' ? doc.votes.kp : null,
    genres: (doc.genres ?? []).map(genre => genre.name).filter((name): name is string => Boolean(name)),
    runtime: typeof doc.movieLength === 'number' ? doc.movieLength : null,
    countries: (doc.countries ?? []).map(country => country.name).filter((name): name is string => Boolean(name))
  }
}

export async function poiskkinoByImdb(imdbId: string, itemId: number): Promise<MovieCard | null> {
  const key = process.env.POISKKINO_API_KEY ?? ''
  if (!key) return null

  const file = join(CACHE_ROOT, `${itemId}.json`)
  if (existsSync(file)) {
    try {
      const cached = JSON.parse(readFileSync(file, 'utf-8')) as { savedAt: number, card: MovieCard }
      if (Date.now() - cached.savedAt < TTL_MS) return cached.card
    } catch {
      // битый кэш — перезапросим
    }
  }

  mkdirSync(CACHE_ROOT, { recursive: true })
  const url = `https://api.poiskkino.dev/v1.4/movie?imdbId=${encodeURIComponent(imdbId)}&limit=1&selectFields=id,name,alternativeName,description,year,rating,votes,genres,countries,movieLength,poster`
  try {
    const { stdout } = await run(
      'curl',
      ['-sS', '--max-time', '15', '--compressed', '-H', `X-API-KEY: ${key}`, url],
      { maxBuffer: 8 * 1024 * 1024 }
    )
    const parsed = JSON.parse(stdout) as { docs?: PoiskkinoDoc[] }
    const doc = parsed.docs?.[0]
    if (!doc) return null
    const card = normalizeCard(itemId, doc)
    const tmp = `${file}.tmp-${process.pid}`
    writeFileSync(tmp, JSON.stringify({ savedAt: Date.now(), card }))
    renameSync(tmp, file)
    return card
  } catch {
    return null
  }
}
