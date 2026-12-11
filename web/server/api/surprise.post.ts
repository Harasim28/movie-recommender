import { requireUser } from '../utils/auth'
import { explicitIds, profileSignals, toPublic } from '../utils/recommendations'
import { backend, popular } from './recs.post'

export default defineEventHandler(async (event) => {
  let userId: number | null = null
  try {
    userId = requireUser(event)
  } catch { /* anonymous uses popular fallback */ }
  const profile = userId === null ? { liked: [], excluded: new Set<number>(), genres: [] as string[] } : profileSignals(userId)
  try {
    if (profile.liked.length === 0) {
      let available = (await popular(event)).filter(item => !profile.excluded.has(item.item_id))
      // Немаппленные витринные тайтлы (сериалы и т.п.) не дают liked_item_ids,
      // но их жанры — полноценный сигнал для персональной выдачи.
      if (profile.genres?.length) {
        const byGenre = available.filter(item => (item.genres ?? []).some(genre => profile.genres.includes(genre)))
        if (byGenre.length >= 3) available = byGenre
      }
      const item = available[Math.floor(Math.random() * available.length)]
      return { item: item ? toPublic(item) : null, reason: profile.genres?.length ? 'profile' as const : 'popular' as const }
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
