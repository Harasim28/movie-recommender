import { getDb } from './db'
import { movieLensId, resolveItemId } from './catalog'

export interface MlItem { item_id: number, title: string, year: number | null, genres: string[], score?: number, rating?: number | null }
export interface PublicItem { itemId: string, movieLensId: number, title: string, year: number | null, genres: string[], score: number, rating: number | null, posterUrl: string, watchUrl: string }

export function profileSignals(userId: number) {
  const db = getDb()
  // В каждом UNION по одному параметру: node:sqlite не размножает бинды.
  const rows = (sql: string) => db.prepare(sql).all(userId, userId, userId) as { item_id: string }[]
  const liked = new Set<number>()
  for (const row of rows('SELECT item_id FROM feedback WHERE user_id=? AND signal=\'like\' UNION SELECT item_id FROM library WHERE user_id=? AND status IN (\'want\',\'watching\',\'watched\') UNION SELECT item_id FROM watch_events WHERE user_id=?')) {
    const id = movieLensId(row.item_id)
    if (id !== null) liked.add(id)
  }
  const excluded = new Set<number>()
  for (const row of rows('SELECT item_id FROM feedback WHERE user_id=? AND signal IN (\'dislike\',\'skip\') UNION SELECT item_id FROM library WHERE user_id=? AND status=\'watched\' UNION SELECT item_id FROM watch_events WHERE user_id=?')) {
    const id = movieLensId(row.item_id)
    if (id !== null) excluded.add(id)
  }
  return { liked: [...liked].slice(0, 20), excluded }
}

export function toPublic(item: MlItem): PublicItem {
  return { itemId: `ml:${item.item_id}`, movieLensId: item.item_id, title: item.title, year: item.year, genres: item.genres ?? [], score: Number(item.score ?? 0), rating: item.rating ?? null, posterUrl: `/api/ml-poster/${item.item_id}`, watchUrl: `https://www.justwatch.com/us/search?q=${encodeURIComponent(item.title)}` }
}
export function explicitIds(ids: unknown): number[] {
  if (!Array.isArray(ids)) return []
  return [...new Set(ids.filter((id): id is string => typeof id === 'string').map(resolveItemId).map(movieLensId).filter((id): id is number => id !== null))].slice(0, 20)
}
