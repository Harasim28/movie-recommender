import { getQuery } from 'h3'
import { CATALOG } from '~/data/catalog'

// Пакетное разрешение id в названия для библиотеки и истории:
// витринные берём из каталога, остальные — из MovieLens-бэкенда.
export default defineEventHandler(async (event) => {
  const raw = String(getQuery(event).ids ?? '').trim()
  const ids = raw ? raw.split(',').map(s => s.trim()).filter(Boolean).slice(0, 200) : []
  if (!ids.length) return { items: [] }

  const base = (useRuntimeConfig(event).movieApi as string).replace(/\/+$/, '')
  const catalog = new Map(CATALOG.map(item => [`cat:${item.id}`, item]))

  const items = await Promise.all(ids.map(async (id) => {
    if (id.startsWith('cat:')) {
      const found = catalog.get(id)
      return found ? { itemId: id, title: found.title, year: found.year, genres: found.genres, posterUrl: `/api/poster?id=${encodeURIComponent(found.id)}` } : null
    }
    const movieLensId = Number(id.startsWith('ml:') ? id.slice(3) : id)
    if (!Number.isInteger(movieLensId) || movieLensId <= 0) return null
    try {
      const item = await $fetch<{ item_id: number, title: string, year: number | null, genres: string }>(`${base}/items/${movieLensId}`)
      return { itemId: `ml:${movieLensId}`, title: item.title, year: item.year, genres: item.genres, posterUrl: `/api/ml-poster/${movieLensId}` }
    } catch {
      return null
    }
  }))

  return { items: items.filter(Boolean) }
})
