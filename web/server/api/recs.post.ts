import type { H3Event } from 'h3'
import { requireUser } from '../utils/auth'
import { explicitIds, profileSignals, toPublic, type MlItem } from '../utils/recommendations'

interface RecPrefs {
  genres?: string[]
  moods?: string[]
  keywords?: string[]
  customMood?: string
  minRating?: number
  eraBias?: number
}
interface Body { likedIds?: string[], limit?: number, prefs?: RecPrefs }
const TIMEOUT = 4000
let popularCache: { at: number, items: MlItem[] } | undefined

// Настроения витрины не существуют в MovieLens — переводим их в жанры,
// иначе панель предпочтений на главной ничего не меняет.
// Жанры витрины русские, MovieLens — английские: без перевода фильтр
// по жанрам не совпадает никогда и панель остаётся мёртвой.
const GENRE_MAP: Record<string, string> = {
  драма: 'Drama', фантастика: 'Sci-Fi', криминал: 'Crime', триллер: 'Thriller',
  боевик: 'Action', детектив: 'Mystery', комедия: 'Comedy', приключения: 'Adventure',
  мелодрама: 'Romance', фэнтези: 'Fantasy', ужасы: 'Horror', анимация: 'Animation',
  исторический: 'History', вестерн: 'Western', музыка: 'Musical', мюзикл: 'Musical',
  военный: 'War', нуар: 'Film-Noir', семейный: 'Children', детский: 'Children',
  документальный: 'Documentary', мультфильм: 'Animation'
}

const MOOD_GENRES: Record<string, string[]> = {
  напряжённое: ['Thriller', 'Horror', 'Mystery'],
  уютное: ['Comedy', 'Family', 'Animation', 'Romance'],
  умное: ['Documentary', 'Drama', 'Mystery'],
  романтичное: ['Romance'],
  безумное: ['Comedy', 'Action'],
  приключенческое: ['Adventure', 'Action', 'Fantasy']
}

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
  // Бэкенд отдаёт максимум 100 строк. Берём срезы по рейтингу (популярные)
  // и по годам (чтобы «новинки» и «классика» реально было из чего выбирать).
  // order=popularity не используем: на 20 строк он считает ~19 секунд.
  const paths = [
    ...[0, 3, 4, 4.3].map(rating => `/items?query=&limit=100&min_rating=${rating}`),
    '/items?query=&limit=100&year_from=1990',
    '/items?query=&limit=100&year_from=2000',
    '/items?query=&limit=100&year_from=2010',
    '/items?query=&limit=100&year_from=2016',
    '/items?query=&limit=100&year_to=1985'
  ]
  const slices = await Promise.all(paths.map(async (path) => {
    const data = await backend<{ items?: { item_id: number, title: string, genres: string, year: number, rating: number, rating_count: number }[] }>(event, path).catch(() => null)
    return Array.isArray(data?.items) ? data.items : []
  }))
  const seen = new Set<number>()
  const rows = slices.flat().filter((row) => {
    if (seen.has(row.item_id)) return false
    seen.add(row.item_id)
    return true
  })
  const raw = rows.map(row => ({ item_id: row.item_id, title: row.title, year: row.year ?? null, genres: typeof row.genres === 'string' ? row.genres.split('|').filter(Boolean) : [], rating: row.rating ?? null, score: (row.rating_count ?? 0) * (row.rating ?? 0) }))
  const max = Math.max(1, ...raw.map(item => item.score ?? 0))
  popularCache = { at: Date.now(), items: raw.map(item => ({ ...item, score: (item.score ?? 0) / max })).sort((a, b) => (b.score ?? 0) - (a.score ?? 0)) }
  return popularCache.items
}

// Бэкенд /recommend/by-profile отдаёт genres строкой («Action|Drama»),
// а популярная ветка — массивом. Приводим к одному виду до фильтрации,
// иначе item.genres.some падает и главная остаётся пустой.
function normalizeItem(item: MlItem): MlItem {
  const genres = item.genres as unknown
  return {
    ...item,
    genres: Array.isArray(genres) ? genres as string[] : String(genres ?? '').split('|').filter(Boolean)
  }
}

function applyPrefs(input: MlItem[], prefs?: RecPrefs): MlItem[] {
  if (!prefs) return input
  const wanted = new Set<string>()
  for (const genre of prefs.genres ?? []) wanted.add(GENRE_MAP[genre.trim().toLowerCase()] ?? genre)
  for (const mood of [...(prefs.moods ?? []), prefs.customMood ?? '']) {
    for (const genre of MOOD_GENRES[mood.trim().toLowerCase()] ?? []) wanted.add(genre)
  }

  let items = input
  if (wanted.size) {
    // Фильтр мягкий: если комбинация слишком узкая, лучше показать хоть что-то.
    const filtered = items.filter(item => (item.genres ?? []).some(genre => wanted.has(genre)))
    if (filtered.length >= 3) items = filtered
  }

  const keywords = (prefs.keywords ?? []).map(word => word.trim().toLowerCase()).filter(Boolean)
  if (keywords.length) {
    const filtered = items.filter(item => keywords.some(word => item.title.toLowerCase().includes(word)))
    if (filtered.length >= 3) items = filtered
  }

  const minRating = Number(prefs.minRating ?? 0)
  if (minRating > 0) {
    // MovieLens-рейтинг пятибалльный, панель — десятибалльная.
    const threshold = minRating > 5 ? minRating / 2 : minRating
    // Рейтинг — жёсткое условие: «мягкий откат» показывал фильмы 3.5 при
    // запрошенных 9 и выглядел как обман.
    items = items.filter(item => (item.rating ?? 0) >= threshold)
  }

  const eraRaw = Number(prefs.eraBias ?? 0)
  // Крайние положения ползунка должны быть видны: только новые или только
  // классика, а не «+0.3 к скору» при разнице в сотни оценок.
  if (eraRaw >= 50) {
    // Каталог MovieLens 100k заканчивается в конце 90-х: «новинки» — это
    // верх датасета, а не 2000-е.
    for (const threshold of [2000, 1994, 1990]) {
      const recent = items.filter(item => (item.year ?? 0) >= threshold)
      if (recent.length >= 3) {
        // «Новинки» — действительно самые свежие, а не просто высокооценённые.
        items = recent.sort((a, b) => ((b.year ?? 0) - (a.year ?? 0)) || ((b.score ?? 0) - (a.score ?? 0)))
        break
      }
    }
  } else if (eraRaw <= -50) {
    const old = items.filter(item => (item.year ?? 9999) <= 1985)
    if (old.length >= 3) items = old
  }

  const era = eraRaw / 100
  // На крайних положениях эпоха уже отфильтрована и отсортирована по году —
  // повторный сдвиг по скору вернул бы 2000-е наверх.
  if (era !== 0 && Math.abs(eraRaw) < 50) {
    const boosted = items.map((item) => {
      const yearFactor = Math.max(0, Math.min(1, ((item.year ?? 1990) - 1970) / 55))
      return { ...item, score: (item.score ?? 0) + era * yearFactor * 0.3 }
    })
    items = boosted.sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
  }

  return items
}

// Если строгие фильтры не оставили ничего, лучше показать профильную выдачу
// с явной пометкой «фильтр ослаблен», чем пустой экран.
function applyWithFallback(input: MlItem[], prefs?: RecPrefs): { items: MlItem[], relaxed: string | null } {
  if (!prefs) return { items: input, relaxed: null }
  const strict = applyPrefs(input, prefs)
  if (strict.length) return { items: strict, relaxed: null }
  const withoutRating = applyPrefs(input, { ...prefs, minRating: 0 })
  if (withoutRating.length) return { items: withoutRating, relaxed: 'rating' }
  const bare = applyPrefs(input, { ...prefs, minRating: 0, genres: [], moods: [], keywords: [], customMood: '' })
  return { items: bare.length ? bare : input, relaxed: 'prefs' }
}

export default defineEventHandler(async (event) => {
  const body = await readBody<Body>(event).catch(() => ({} as Body))
  const limit = Math.min(Math.max(Number(body?.limit) || 9, 1), 50)
  const prefs = body?.prefs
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
      const pool = (await popular(event)).map(normalizeItem).filter(item => !excluded.has(item.item_id))
      const applied = applyWithFallback(pool, prefs)
      const filtered = applied.items
      // После буста эры score может выйти за 1 — нормализуем, чтобы UI
      // показывал проценты, а не «1136%».
      const max = Math.max(1, ...filtered.map(item => item.score ?? 0))
      const items = filtered.slice(0, limit).map(item => toPublic({ ...item, score: (item.score ?? 0) / max }))
      return { items, source: 'backend' as const, reason: 'popular', relaxed: applied.relaxed }
    } catch { return { items: [], source: 'fallback' as const, reason: 'backend-unavailable' } }
  }
  try {
    const response = await backend<{ items: MlItem[] }>(event, '/recommend/by-profile', { method: 'POST', body: { liked_item_ids: likedIds, exclude_item_ids: [...excluded], k: Math.min(limit * 6, 50) } })
    // У профильной выдачи нет поля rating: добираем точечным поиском по
    // названию (локальный бэкенд, параллельно), иначе фильтр по рейтингу
    // отбросил бы всё. Совпадение проверяем по item_id.
    const ratingById = new Map((await popular(event).catch(() => [] as MlItem[])).map(item => [item.item_id, item.rating]))
    const normalized = await Promise.all((response.items ?? []).map(async (item) => {
      const base = normalizeItem(item)
      if (base.rating != null) return base
      const known = ratingById.get(base.item_id)
      if (known != null) return { ...base, rating: known }
      const query = encodeURIComponent(base.title.replace(/\s*\(\d{4}\)\s*$/, ''))
      try {
        const found = await backend<{ items?: { item_id: number, rating: number }[] }>(event, `/items?query=${query}&limit=1`)
        const hit = found?.items?.[0]
        return { ...base, rating: hit?.item_id === base.item_id ? hit.rating : null }
      } catch { return base }
    }))
    const applied = applyWithFallback(normalized.filter(item => !excluded.has(item.item_id)), prefs)
    const items = applied.items.slice(0, limit).map(toPublic)
    return { items, source: 'backend' as const, relaxed: applied.relaxed }
  } catch { return { items: [], source: 'fallback' as const, reason: 'backend-unavailable' } }
})

export { backend, popular, applyPrefs }
