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
    // MovieLens хранит год прямо в названии: «Braveheart (1995)».
    // TMDB по такому запросу не находит фильм.
    const cleanTitle = item.title.replace(/\s*\(\d{4}\)\s*$/, '')
    return {
      id: itemId,
      title: cleanTitle,
      enTitle: cleanTitle,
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
