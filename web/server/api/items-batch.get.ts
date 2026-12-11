import { getQuery } from 'h3'
import { CATALOG } from '~/data/catalog'

// Пакетное разрешение id в названия для библиотеки и истории:
// витринные берём из каталога, остальные — из MovieLens-бэкенда.
export default defineEventHandler(async (event) => {
  const raw = String(getQuery(event).ids ?? '').trim()
  const ids = raw ? raw.split(',').map(s => s.trim()).filter(Boolean).slice(0, 200) : []
  if (!ids.length) return { items: [] }

  const base = (useRuntimeConfig(event).movieApi as string).replace(/\/+$/, '')
  // Ключи витрины бывают двумя видами: cat:matrix и голый matrix
  // (в т.ч. для 42 тайтлов без соответствия в MovieLens — сериалы и др.).
  const catalog = new Map(CATALOG.map(item => [item.id, item]))
  const lookup = (id: string) => catalog.get(id) ?? (id.startsWith('cat:') ? catalog.get(id.slice(4)) : undefined)

  const items = await Promise.all(ids.map(async (id) => {
    const found = lookup(id)
    if (found) {
      return { itemId: id, title: found.title, year: found.year, genres: found.genres, posterUrl: `/api/poster?id=${encodeURIComponent(found.id)}` }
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
