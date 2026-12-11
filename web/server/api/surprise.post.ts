import { requireUser } from '../utils/auth'
import { explicitIds, profileSignals, toPublic } from '../utils/recommendations'
import { backend, popular } from './recs.post'

export default defineEventHandler(async (event) => {
  let userId: number | null = null
  try {
    userId = requireUser(event)
  } catch { /* anonymous uses popular fallback */ }
  const profile = userId === null ? { liked: [], excluded: new Set<number>() } : profileSignals(userId)
  try {
    if (profile.liked.length === 0) {
      const available = (await popular(event)).filter(item => !profile.excluded.has(item.item_id))
      const item = available[Math.floor(Math.random() * available.length)]
      return { item: item ? toPublic(item) : null, reason: 'popular' as const }
    }
    const response = await backend<{ items: Parameters<typeof toPublic>[0][] }>(event, '/recommend/by-profile', { method: 'POST', body: { liked_item_ids: profile.liked, exclude_item_ids: [...profile.excluded], k: 30 } })
    const available = (response.items ?? []).filter(item => !profile.excluded.has(item.item_id))
    const item = available[Math.floor(Math.random() * available.length)]
    return { item: item ? toPublic(item) : null, reason: 'profile' as const }
  } catch {
    return { item: null, reason: profile.liked.length ? 'profile' as const : 'popular' as const }
  }
})

void explicitIds
