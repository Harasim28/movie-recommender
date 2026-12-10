import kpMapRaw from '~~/app/data/kp-map.json'
import linksMap from '~~/app/data/links-map.json'
import { fallbackCard, kinopoiskFilm } from '~~/server/utils/kinopoisk'
import { tmdbEnabled, tmdbMovie } from '~~/server/utils/tmdb'

// Карточка фильма «по API»: MovieLens item_id → IMDb id → kinopoisk id (Wikidata) →
// Kinopoisk API Unofficial (русское название, описание, постер). Если ключа нет или
// фильма нет в Кинопоиске — отдаём фолбэк: русское название из Wikidata + данные MovieLens.

interface LinkEntry {
  i?: string | null
  t?: number | null
}

interface KpEntry {
  kp?: number
  ru?: string
}

interface BackendItem {
  item_id: number
  title?: string | null
  year?: number | null
  genres?: string | null
  rating?: number | null
  rating_count?: number | null
}

const links = linksMap as Record<string, LinkEntry>
const kpIds = kpMapRaw as Record<string, KpEntry>

export default defineEventHandler(async (event) => {
  const itemId = Number.parseInt(getRouterParam(event, 'id') ?? '', 10)
  if (!Number.isFinite(itemId) || itemId <= 0) {
    throw createError({ statusCode: 400, statusMessage: 'некорректный id' })
  }

  const link = links[String(itemId)]
  const imdb = link?.i ?? null
  const tmdbId = link?.t ?? null
  const kpEntry = imdb ? kpIds[imdb] : undefined
  const kpId = kpEntry?.kp ?? null

  // TMDB первым: русские карточки (language=ru-RU) и богатые постеры.
  if (tmdbId && tmdbEnabled()) {
    const tmdb = await tmdbMovie(tmdbId)
    if (tmdb && tmdb.title) {
      return {
        ok: true,
        source: 'tmdb',
        card: {
          itemId,
          kpId,
          title: tmdb.title,
          originalTitle: tmdb.originalTitle,
          year: tmdb.year,
          overview: tmdb.overview,
          posterUrl: tmdb.posterPath ? `/api/poster?p=${encodeURIComponent(tmdb.posterPath)}&s=w500` : null,
          rating: tmdb.voteAverage,
          ratingCount: tmdb.voteCount,
          genres: tmdb.genres,
          runtime: tmdb.runtime,
          countries: [],
          source: 'tmdb'
        }
      }
    }
  }

  if (kpId) {
    const card = await kinopoiskFilm(kpId, itemId)
    if (card) return { ok: true, source: 'kinopoisk', card }
  }

  const apiBase = String(useRuntimeConfig(event).movieApi).replace(/\/+$/, '')
  const ml = await $fetch<BackendItem>(`${apiBase}/items/${itemId}`).catch(() => null)
  if (!ml) {
    return { ok: false, source: 'none', card: null }
  }

  return {
    ok: true,
    source: 'fallback',
    card: fallbackCard(itemId, kpId, kpEntry?.ru ?? null, {
      title: ml.title ?? '',
      year: ml.year ?? null,
      genres: (ml.genres ?? '').split('|').filter(Boolean),
      // MovieLens хранит 0.5–5, на витрине — 10-балльная шкала.
      rating: typeof ml.rating === 'number' ? Math.round(ml.rating * 2 * 10) / 10 : null
    })
  }
})
