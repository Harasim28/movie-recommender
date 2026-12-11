import type { H3Event } from 'h3'
import { requireUser } from '../utils/auth'
import { explicitIds, profileSignals, toPublic, type MlItem } from '../utils/recommendations'

interface Body { likedIds?: string[], limit?: number, mode?: 'profile' | 'surprise' }
const TIMEOUT = 4000
let popularCache: { at: number, items: MlItem[] } | undefined

async function backend<T>(event: H3Event, path: string, options: Record<string, unknown> = {}) {
  const base = (useRuntimeConfig(event).movieApi as string).replace(/\/+$/, '')
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), TIMEOUT)
  try {
    return await $fetch<T>(`${base}${path}`, { ...options, signal: controller.signal })
  } finally {
    clearTimeout(timer)
  }
}
async function popular(event: H3Event) {
  if (popularCache && Date.now() - popularCache.at < 60000) return popularCache.items
  const data = await backend<{ items?: { item_id: number, title: string, genres: string, year: number, rating: number, rating_count: number }[] }>(event, '/items?query=&limit=100')
  const rows = Array.isArray(data?.items) ? data.items : []
  popularCache = { at: Date.now(), items: rows.map(row => ({ item_id: row.item_id, title: row.title, year: row.year ?? null, genres: typeof row.genres === 'string' ? row.genres.split('|').filter(Boolean) : [], score: (row.rating_count ?? 0) * (row.rating ?? 0) })).sort((a, b) => (b.score ?? 0) - (a.score ?? 0)) }
  return popularCache.items
}

export default defineEventHandler(async (event) => {
  const body = await readBody<Body>(event).catch(() => ({} as Body))
  const limit = Math.min(Math.max(Number(body?.limit) || 9, 1), 50)
  let userId: number | null = null
  try {
    userId = requireUser(event)
  } catch { /* anonymous uses explicit signals only */ }
  const profile = userId === null ? { liked: [], excluded: new Set<number>() } : profileSignals(userId)
  const liked = explicitIds(body?.likedIds)
  const likedIds = liked.length > 0 ? liked : profile.liked
  const excluded = profile.excluded
  if (likedIds.length === 0) {
    try {
      const items = (await popular(event)).filter(item => !excluded.has(item.item_id)).slice(0, limit).map(toPublic)
      return { items, source: 'backend' as const, reason: 'popular' }
    } catch { return { items: [], source: 'fallback' as const, reason: 'backend-unavailable' } }
  }
  try {
    const response = await backend<{ items: MlItem[] }>(event, '/recommend/by-profile', { method: 'POST', body: { liked_item_ids: likedIds, exclude_item_ids: [...excluded], k: Math.min(limit * 2, 50) } })
    const items = (response.items ?? []).filter(item => !excluded.has(item.item_id)).slice(0, limit).map(toPublic)
    return { items, source: 'backend' as const }
  } catch { return { items: [], source: 'fallback' as const, reason: 'backend-unavailable' } }
})

export { backend, popular }
