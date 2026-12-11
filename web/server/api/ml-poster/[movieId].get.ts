import { tmdbImage, tmdbSearch } from '~~/server/utils/tmdb'

// Постер для фильма MovieLens: в датасете постеров нет, поэтому ищем карточку
// в TMDB по названию и году. Результат поиска кэшируем в памяти процесса:
// карточка фильма не меняется, а промахи TMDB повторять смысла нет.
interface SearchCacheEntry { at: number, path: string | null }
const SEARCH_TTL = 30 * 24 * 60 * 60 * 1000
const cache = new Map<number, SearchCacheEntry>()

function cleanTitle(raw: string): string {
  return raw.replace(/\s*\(\d{4}\)\s*$/, '').trim()
}

export default defineEventHandler(async (event) => {
  const movieId = Number(getRouterParam(event, 'movieId'))
  if (!Number.isInteger(movieId) || movieId <= 0) {
    throw createError({ statusCode: 400, statusMessage: 'некорректный movieId' })
  }

  let entry = cache.get(movieId)
  // Провал поиска часто означает недоступный tor, а не отсутствие постера:
  // такой промах держим недолго, чтобы карточка восстановилась сама.
  const ttl = entry?.path ? SEARCH_TTL : 10 * 60 * 1000
  if (!entry || Date.now() - entry.at > ttl) {
    const base = (useRuntimeConfig(event).movieApi as string).replace(/\/+$/, '')
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 4000)
    let item: { title?: string, year?: number | null } | null
    try {
      item = await $fetch<{ title?: string, year?: number | null }>(`${base}/items/${movieId}`, { signal: controller.signal })
    } catch {
      item = null
    } finally {
      clearTimeout(timer)
    }

    let path: string | null = null
    if (item?.title && item.year) {
      const found = await tmdbSearch(cleanTitle(item.title), Number(item.year), 'movie')
      const poster = found?.poster_path
      if (typeof poster === 'string' && poster.startsWith('/')) path = poster
    }
    entry = { at: Date.now(), path }
    cache.set(movieId, entry)
    if (cache.size > 5000) cache.delete(cache.keys().next().value as number)
  }

  const data = entry.path ? await tmdbImage(entry.path, 'w500') : null
  if (!data) {
    throw createError({ statusCode: 404, statusMessage: 'постер не найден' })
  }
  setHeader(event, 'content-type', 'image/jpeg')
  setHeader(event, 'cache-control', 'public, max-age=2592000, immutable')
  return data
})
