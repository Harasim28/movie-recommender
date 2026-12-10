import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

// Карта «id каталога фронта → movieId MovieLens», генерируется скриптом бэкенда:
// scripts/build_catalog_map.py (см. ~/Study/movie-recommender).
interface CatalogMap {
  items: Record<string, number>
  unmatched: string[]
}

function loadCatalogMap(): CatalogMap {
  try {
    const raw = readFileSync(resolve(process.cwd(), 'app/data/catalog-map.json'), 'utf-8')
    const parsed = JSON.parse(raw) as Partial<CatalogMap>
    return { items: parsed.items ?? {}, unmatched: parsed.unmatched ?? [] }
  } catch {
    // Карты нет или она битая — фронт просто остаётся на локальном движке.
    return { items: {}, unmatched: [] }
  }
}

const catalogMap: CatalogMap = loadCatalogMap()

const BACKEND_TIMEOUT_MS = 2000

interface RecsBody {
  likedIds?: string[]
  limit?: number
}

interface BackendItem {
  item_id: number
  score: number
}

function isCatalogId(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

export default defineEventHandler(async (event) => {
  const body = await readBody<RecsBody>(event)
  const rawLiked = body?.likedIds
  const likedIds: string[] = Array.isArray(rawLiked) ? rawLiked.filter(isCatalogId) : []
  const limit = Math.min(Math.max(Number(body?.limit) || 9, 1), 50)

  const likedMovieIds = likedIds
    .map(id => catalogMap.items[id])
    .filter((id): id is number => typeof id === 'number')

  if (likedMovieIds.length === 0) {
    return { items: [], source: 'fallback' as const, reason: 'no-mapped-likes' }
  }

  const apiBase = (useRuntimeConfig(event).movieApi as string).replace(/\/+$/, '')
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), BACKEND_TIMEOUT_MS)

  try {
    const response = await $fetch<{ items: BackendItem[] }>(`${apiBase}/recommend/by-profile`, {
      method: 'POST',
      body: {
        liked_item_ids: likedMovieIds,
        k: Math.min(limit * 3, 50),
        // Считаем только по каталогу фронта: остальные фильмы MovieLens нечем показать.
        candidate_item_ids: Object.values(catalogMap.items)
      },
      signal: controller.signal
    })
    const idToCatalogId = new Map<number, string>()
    for (const [catalogId, movieId] of Object.entries(catalogMap.items)) idToCatalogId.set(movieId, catalogId)

    const items = (response.items ?? [])
      .map(item => ({ catalogId: idToCatalogId.get(item.item_id), score: item.score }))
      .filter((item): item is { catalogId: string, score: number } => Boolean(item.catalogId))
      .slice(0, limit)

    return items.length > 0
      ? { items, source: 'backend' as const }
      : { items: [], source: 'fallback' as const, reason: 'no-mapped-results' }
  } catch (error) {
    return {
      items: [],
      source: 'fallback' as const,
      reason: error instanceof Error ? error.name : 'backend-error'
    }
  } finally {
    clearTimeout(timer)
  }
})
