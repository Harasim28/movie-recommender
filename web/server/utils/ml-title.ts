import type { H3Event } from 'h3'
import type { Title } from '~~/app/data/catalog'

// MovieLens-карточка не знает жанрово-настроенческих полей витрины, но для
// метаданных и рейтингов TMDB достаточно названия и года, а тип у MovieLens — фильм.
export async function mlTitle(event: H3Event, itemId: string): Promise<Title | null> {
  const movieLensId = Number(itemId.startsWith('ml:') ? itemId.slice(3) : itemId)
  if (!Number.isInteger(movieLensId) || movieLensId <= 0) return null
  const base = (useRuntimeConfig(event).movieApi as string).replace(/\/+$/, '')
  try {
    const item = await $fetch<{ item_id: number, title: string, year: number | null, genres: string, rating?: number }>(`${base}/items/${movieLensId}`)
    return {
      id: itemId,
      title: item.title,
      enTitle: item.title,
      type: 'фильм',
      year: item.year ?? 0,
      genres: typeof item.genres === 'string' ? item.genres.split('|').filter(Boolean) : [],
      moods: [],
      keywords: [],
      rating: item.rating ?? 0,
      desc: ''
    }
  } catch {
    return null
  }
}
