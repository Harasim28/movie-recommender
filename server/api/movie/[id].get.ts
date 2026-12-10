import linksMap from '~~/app/data/links-map.json'
import { poiskkinoByImdb } from '~~/server/utils/poiskkino'

// Карточка фильма «по API»: MovieLens item_id → IMDb id → ПоискКино (русские данные).
// Без ключа ПоискКино отдаём то, что есть в MovieLens: название, год, жанры, рейтинг.

interface LinkEntry {
  i?: string | null
  t?: number | null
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

export default defineEventHandler(async (event) => {
  const idParam = getRouterParam(event, 'id') ?? ''
  const itemId = Number.parseInt(idParam, 10)
  if (!Number.isFinite(itemId) || itemId <= 0) {
    throw createError({ statusCode: 400, statusMessage: 'некорректный id' })
  }

  const link = links[String(itemId)]
  if (link?.i) {
    const card = await poiskkinoByImdb(link.i, itemId)
    if (card) return { ok: true, source: 'poiskkino', card }
  }

  const apiBase = String(useRuntimeConfig(event).movieApi).replace(/\/+$/, '')
  const fallback = await $fetch<BackendItem>(`${apiBase}/items/${itemId}`).catch(() => null)
  if (!fallback) {
    return { ok: false, source: 'none', card: null }
  }

  const rawTitle = (fallback.title ?? '').replace(/\s*\(\d{4}\)\s*$/, '')
  return {
    ok: true,
    source: 'movielens',
    card: {
      itemId,
      kpId: null,
      title: rawTitle,
      originalTitle: rawTitle,
      year: fallback.year ?? null,
      overview: '',
      posterUrl: null,
      // MovieLens хранит 0.5–5, на витрине КиноПоиска — 10-балльная шкала.
      rating: typeof fallback.rating === 'number' ? Math.round(fallback.rating * 2 * 10) / 10 : null,
      ratingCount: fallback.rating_count ?? null,
      genres: (fallback.genres ?? '').split('|').filter(Boolean),
      runtime: null,
      countries: []
    }
  }
})
