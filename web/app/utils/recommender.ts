import type { Title } from '~/data/catalog'

export interface Prefs {
  genres: string[]
  moods: string[]
  keywords: string[] // свободные теги пользователя
  minRating: number // 1..9
  eraBias: number // -100 (классика) .. +100 (только новинки)
  likedIds: string[]
  customMood: string
}

export interface Reason {
  label: string
}

export interface Match {
  item: Title
  percent: number
  reasons: Reason[]
}

// Веса компонентов скора (в сумме 100)
export const WEIGHTS = {
  genre: 25, // совпадение по жанрам
  mood: 20, // совпадение по настроению
  keywords: 20, // совпадение по ключевым словам / свободным тегам
  liked: 15, // похожесть на выбранные тайтлы (жанры, настроения и теги)
  era: 10, // свежесть / эра
  rating: 10 // рейтинг-приоритет
}

const norm = (v: number, max: number) => (max > 0 ? Math.max(0, Math.min(1, v / max)) : 0)

function likedPool(catalog: Title[], likedIds: string[]): Title[] {
  return likedIds
    .map(id => catalog.find(t => t.id === id))
    .filter((t): t is Title => Boolean(t))
}

// похожесть тайтла на «пул любимых»: средняя доля пересечений жанров, настроений и тегов.
// Теги добавлены внутрь likedScore с небольшим весом (0.2), чтобы «похоже на» учитывало
// и свободные ключевые слова: s = sameType * (0.5*genre + 0.3*mood + 0.2*keywords).
function likedScore(item: Title, pool: Title[]): number {
  if (!pool.length) return 0
  let best = 0
  for (const liked of pool) {
    const gi = item.genres.filter(g => liked.genres.includes(g)).length
    const gd = Math.max(item.genres.length, liked.genres.length, 1)
    const mi = item.moods.filter(m => liked.moods.includes(m)).length
    const md = Math.max(item.moods.length, liked.moods.length, 1)
    const ki = item.keywords.filter(k => liked.keywords.includes(k)).length
    const kd = Math.max(item.keywords.length, liked.keywords.length, 1)
    const sameType = item.type === liked.type ? 1 : 0.85
    const s = sameType * (0.5 * norm(gi, gd) + 0.3 * norm(mi, md) + 0.2 * norm(ki, kd))
    best = Math.max(best, s)
  }
  return best
}

// позиция тайтла на оси «классика…новинки», сравнивается с bias пользователя
function eraScore(item: Title, eraBias: number): number {
  const year = Number.isFinite(item.year) && item.year > 1900 ? item.year : 2000
  const yearPos = ((year - 1960) / (2024 - 1960)) * 200 - 100 // -100..100
  return Math.max(0, 1 - Math.abs(eraBias - yearPos) / 100)
}

// доля пересечения тегов пользователя с тегами тайтла; нет тегов/пересечений → 0
function keywordScore(item: Title, userTags: string[]): { score: number, hits: string[] } {
  if (!userTags.length || !item.keywords.length) return { score: 0, hits: [] }
  const hits = item.keywords.filter(k => userTags.includes(k))
  return { score: norm(hits.length, userTags.length), hits }
}

export function recommend(catalog: Title[], prefs: Prefs, limit = 9): Match[] {
  const userMoods = [...prefs.moods, ...(prefs.customMood.trim() ? [prefs.customMood.trim()] : [])]
  const userTags = prefs.keywords.map(k => k.trim()).filter(Boolean)
  const pool = likedPool(catalog, prefs.likedIds)
  const likedSet = new Set(prefs.likedIds)

  const scored = catalog
    .filter(t => !likedSet.has(t.id) && t.rating >= prefs.minRating)
    .map((item) => {
      const reasons: Reason[] = []
      let score = 0

      // 1. жанры
      const genreHit = item.genres.filter(g => prefs.genres.includes(g))
      const genrePart = prefs.genres.length
        ? norm(genreHit.length, item.genres.length) * WEIGHTS.genre
        : 0
      score += genrePart

      // 2. настроение
      const moodHit = item.moods.filter(m => userMoods.includes(m))
      const moodPart = userMoods.length
        ? norm(moodHit.length, item.moods.length) * WEIGHTS.mood
        : 0
      score += moodPart

      // 3. ключевые слова
      const kw = keywordScore(item, userTags)
      score += kw.score * WEIGHTS.keywords

      // 4. похожесть на любимые
      const likedPart = likedScore(item, pool) * WEIGHTS.liked
      score += likedPart

      // 5. эра
      score += eraScore(item, prefs.eraBias) * WEIGHTS.era

      // 6. рейтинг
      score += ((item.rating - 1) / 9) * WEIGHTS.rating

      // причины
      if (genreHit.length) reasons.push({ label: `совпадение по жанрам: ${genreHit.slice(0, 3).join(', ')}` })
      if (moodHit.length) reasons.push({ label: `настроение: ${moodHit[0]}` })
      if (kw.hits.length) reasons.push({ label: `тег «${kw.hits[0]}»` })
      const twin = pool.find(l => likedScore(item, [l]) >= 0.5 && l.id !== item.id)
      if (twin && likedPart >= WEIGHTS.liked * 0.4) reasons.push({ label: `похоже на «${twin.title}»` })
      if (item.rating >= 8.5) reasons.push({ label: `высокий рейтинг ${item.rating.toFixed(1)}` })
      if (prefs.eraBias <= -40 && item.year <= 2000) reasons.push({ label: `классика ${item.year} года` })
      if (prefs.eraBias >= 40 && item.year >= 2019) reasons.push({ label: `свежее: ${item.year}` })

      // нормализация в 55..99% — «процент совпадения»
      const percent = Math.round(Math.min(99, 55 + score * 0.44))

      return { item, percent, reasons } satisfies Match
    })
    .sort((a, b) => b.percent - a.percent || b.item.rating - a.item.rating)
    .slice(0, limit)

  // «свой» тега настроения может не быть в каталоге — отфильтровать пустые причины
  for (const m of scored) m.reasons = m.reasons.slice(0, 3)
  return scored
}
