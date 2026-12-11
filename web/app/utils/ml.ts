export interface MlItem {
  itemId: string
  movieLensId: number
  title: string
  year: number | null
  genres: string[]
  score?: number
  rating?: number | null
  posterUrl?: string
  watchUrl?: string
}

export function mlWatchUrl(title: string, year: number | null): string {
  return `https://www.justwatch.com/ru/search?q=${encodeURIComponent(`${title}${year ? ` (${year})` : ''}`)}`
}

export function genreList(value: string | string[] | undefined): string[] {
  if (!value) return []
  return Array.isArray(value) ? value : value.split('|').filter(Boolean)
}
