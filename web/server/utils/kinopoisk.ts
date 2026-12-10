import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'

// Kinopoisk API Unofficial: карточка по kinopoisk id (500 запросов в сутки бесплатно).
// Кэш — навсегда: метаданные фильма не меняются, а лимит расходуем только на новые карточки.
const CACHE_ROOT = join(homedir(), '.cache', 'kinovektor', 'kinopoisk')
const API_BASE = 'https://kinopoiskapiunofficial.tech/api/v2.2/films'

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
  source: 'kinopoisk' | 'fallback'
}

interface KinopoiskFilm {
  kinopoiskId?: number
  nameRu?: string | null
  nameOriginal?: string | null
  description?: string | null
  year?: number | null
  posterUrl?: string | null
  posterUrlPreview?: string | null
  ratingKinopoisk?: number | null
  ratingImdb?: number | null
  ratingKinopoiskVoteCount?: number | null
  genres?: { genre?: string | null }[]
  countries?: { country?: string | null }[]
  filmLength?: number | null
}

export function fallbackCard(
  itemId: number,
  kpId: number | null,
  ruTitle: string | null,
  ml: { title: string, year: number | null, genres: string[], rating: number | null } | null
): MovieCard {
  const rawTitle = ml?.title ?? ''
  const cleanTitle = rawTitle.replace(/\s*\(\d{4}\)\s*$/, '')
  return {
    itemId,
    kpId,
    title: ruTitle || cleanTitle || 'Без названия',
    originalTitle: cleanTitle,
    year: ml?.year ?? null,
    overview: '',
    posterUrl: kpId ? `https://st.kp.yandex.net/images/film_iphone/iphone360_${kpId}.jpg` : null,
    rating: ml?.rating ?? null,
    ratingCount: null,
    genres: ml?.genres ?? [],
    runtime: null,
    countries: [],
    source: 'fallback'
  }
}

export async function kinopoiskFilm(kpId: number, itemId: number): Promise<MovieCard | null> {
  const key = process.env.KINOPOISK_API_KEY ?? ''
  if (!key) return null

  const file = join(CACHE_ROOT, `${itemId}.json`)
  if (existsSync(file)) {
    try {
      const cached = JSON.parse(readFileSync(file, 'utf-8')) as { card: MovieCard }
      if (cached.card) return { ...cached.card, source: 'kinopoisk' }
    } catch {
      // битый кэш — перезапросим
    }
  }

  mkdirSync(CACHE_ROOT, { recursive: true })
  try {
    const response = await $fetch<KinopoiskFilm>(`${API_BASE}/${kpId}`, {
      headers: { 'X-API-KEY': key, 'accept': 'application/json' },
      timeout: 15000
    })
    const card: MovieCard = {
      itemId,
      kpId,
      title: response.nameRu || response.nameOriginal || '',
      originalTitle: response.nameOriginal || response.nameRu || '',
      year: response.year ?? null,
      overview: (response.description || '').trim(),
      posterUrl: response.posterUrlPreview || response.posterUrl || null,
      rating: response.ratingKinopoisk ?? response.ratingImdb ?? null,
      ratingCount: response.ratingKinopoiskVoteCount ?? null,
      genres: (response.genres ?? []).map(genre => genre.genre).filter((name): name is string => Boolean(name)),
      runtime: response.filmLength ?? null,
      countries: (response.countries ?? []).map(country => country.country).filter((name): name is string => Boolean(name)),
      source: 'kinopoisk'
    }
    const tmp = `${file}.tmp-${process.pid}`
    writeFileSync(tmp, JSON.stringify({ savedAt: Date.now(), card }))
    renameSync(tmp, file)
    return card
  } catch {
    return null
  }
}
