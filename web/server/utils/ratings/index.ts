import { getDb, now } from '../db'
import { tmdbApi, tmdbMovie, tmdbSearch } from '../tmdb'
import { CATALOG, type Title } from '~~/app/data/catalog'
import { TMDB_OVERRIDES } from './overrides'

export interface RatingProvider { id: string, label: string, website: string, fetch(item: Title, tmdbId: number): Promise<{ score: number, votes?: number, url?: string } | null> }
const providers: RatingProvider[] = [{
  id: 'tmdb',
  label: 'TMDB',
  website: 'https://www.themoviedb.org',
  async fetch(item, tmdbId) {
    const card = item.type === 'сериал' ? await tmdbApi<Record<string, unknown>>(`/tv/${tmdbId}`, { language: 'en-US' }) : await tmdbMovie(tmdbId, 'en-US')
    const raw = card as Record<string, unknown> | null
    const score = typeof raw?.vote_average === 'number' ? raw.vote_average : (raw as { voteAverage?: number } | null)?.voteAverage
    const votes = typeof raw?.vote_count === 'number' ? raw.vote_count : (raw as { voteCount?: number } | null)?.voteCount
    if (score == null) return null
    return { score, votes: votes ?? undefined, url: `https://www.themoviedb.org/${item.type === 'сериал' ? 'tv' : 'movie'}/${tmdbId}` }
  }
}]
const byId = new Map(CATALOG.map(item => [item.id, item]))
const META_TTL = 30 * 86400000

export async function resolveMeta(itemId: string, itemOverride?: Title) {
  // Для ml:<id> карточки MovieLens нет в витринном каталоге — её передаёт эндпоинт.
  const item = itemOverride ?? byId.get(itemId)
  if (!item) return { item: null, tmdbId: null, reason: 'unknown item' }
  const cached = getDb().prepare('SELECT tmdb_id, json, updated_at FROM meta_cache WHERE item_id=?').get(itemId) as { tmdb_id: number | null, json: string, updated_at: string } | undefined
  // Неудачный поиск в TMDB кэшируем на час: иначе одна сетевая ошибка
  // «замораживает» карточку без оценок на 30 дней.
  const ttl = cached?.tmdb_id ? META_TTL : 3600000
  if (cached && Date.now() - Date.parse(cached.updated_at) < ttl) {
    const cachedMeta = JSON.parse(cached.json) as Record<string, unknown>
    const complete = cachedMeta.tmdbId === cached.tmdb_id && typeof cachedMeta.overview === 'string' && (item.type === 'сериал' ? Number(cachedMeta.avgEpisodeMin) > 0 : !cachedMeta.collection || (cachedMeta.collection as { parts?: unknown[] }).parts?.length !== 0)
    if (complete && cached.tmdb_id) return { item, tmdbId: cached.tmdb_id, meta: cachedMeta }
  }
  const found = cached?.tmdb_id ? { id: cached.tmdb_id } : (TMDB_OVERRIDES[itemId] ? { id: TMDB_OVERRIDES[itemId] } : await tmdbSearch(item.enTitle ?? item.title, item.year, item.type === 'сериал' ? 'tv' : 'movie'))
  const tmdbId = typeof found?.id === 'number' ? found.id : null
  let meta: Record<string, unknown> = { itemId, tmdbId, kind: item.type === 'сериал' ? 'series' : 'movie', overview: '', runtimeMin: null, seasons: null, episodes: null, avgEpisodeMin: null, collection: null }
  if (tmdbId) {
    const isSeries = item.type === 'сериал'
    const detail = await tmdbApi<Record<string, unknown>>(`/${isSeries ? 'tv' : 'movie'}/${tmdbId}`, { language: 'ru-RU' })
    if (detail) {
      let avgEpisodeMin: number | null = Array.isArray(detail.episode_run_time) && detail.episode_run_time.length ? (detail.episode_run_time as number[]).reduce((a, b) => a + b, 0) / detail.episode_run_time.length : null
      if (isSeries && !avgEpisodeMin && Number(detail.number_of_seasons) > 0) {
        const runtimes: number[] = []
        for (let season = 1; season <= Number(detail.number_of_seasons); season++) {
          const seasonData = await tmdbApi<{ episodes?: { runtime?: number | null }[] }>(`/tv/${tmdbId}/season/${season}`, { language: 'en-US' })
          for (const episode of seasonData?.episodes ?? []) if (episode.runtime) runtimes.push(episode.runtime)
        }
        if (runtimes.length) avgEpisodeMin = runtimes.reduce((a, b) => a + b, 0) / runtimes.length
      }
      meta = { ...meta, overview: typeof detail.overview === 'string' ? detail.overview : '', runtimeMin: isSeries ? null : detail.runtime ?? null, seasons: isSeries ? detail.number_of_seasons ?? null : null, episodes: isSeries ? detail.number_of_episodes ?? null : null, avgEpisodeMin }
      if (!isSeries && detail.belongs_to_collection && typeof detail.belongs_to_collection === 'object') {
        const collectionId = (detail.belongs_to_collection as { id?: number }).id
        const collection = collectionId ? await tmdbApi<{ name?: string, parts?: Record<string, unknown>[] }>(`/collection/${collectionId}`, { language: 'ru-RU' }) : null
        const parts = (collection?.parts ?? []).sort((a, b) => String(a.release_date ?? '').localeCompare(String(b.release_date ?? ''))).map((part, index) => {
          const partId = Number(part.id)
          const linked = [...byId.values()].find(candidate => candidate.id !== itemId && candidate.title === part.title)
          return { title: part.title, year: Number(String(part.release_date ?? '').slice(0, 4)) || null, order: index + 1, tmdbId: partId, ...(linked ? { itemId: linked.id } : {}) }
        })
        meta.collection = { name: collection?.name ?? (detail.belongs_to_collection as { name?: string }).name ?? '', parts }
      }
    }
  }
  getDb().prepare('INSERT OR REPLACE INTO meta_cache(item_id,tmdb_id,json,updated_at) VALUES(?,?,?,?)').run(itemId, tmdbId, JSON.stringify(meta), now())
  return { item, tmdbId, meta, reason: tmdbId ? undefined : 'TMDB match not found' }
}

export async function getRatings(itemId: string, itemOverride?: Title) {
  const resolved = await resolveMeta(itemId, itemOverride)
  if (!resolved.item || !resolved.tmdbId) return { ratings: [], average: null, error: 'unavailable' }
  const ratings = [] as { provider: string, label: string, score: number, votes?: number, url?: string }[]
  for (const provider of providers) {
    const cached = getDb().prepare('SELECT score,votes,url,fetched_at FROM ratings_cache WHERE item_id=? AND provider=?').get(itemId, provider.id) as { score: number, votes?: number, url?: string, fetched_at: string } | undefined
    if (cached && Date.now() - Date.parse(cached.fetched_at) < 7 * 86400000) ratings.push({ provider: provider.id, label: provider.label, ...cached })
    else {
      const result = await provider.fetch(resolved.item, resolved.tmdbId)
      if (result) {
        getDb().prepare('INSERT OR REPLACE INTO ratings_cache VALUES(?,?,?,?,?,?)').run(itemId, provider.id, result.score, result.votes ?? null, result.url ?? null, now())
        ratings.push({ provider: provider.id, label: provider.label, ...result })
      }
    }
  }
  const totalVotes = ratings.reduce((sum, rating) => sum + (rating.votes ?? 0), 0)
  return { ratings, average: totalVotes ? { score: ratings.reduce((sum, rating) => sum + rating.score * (rating.votes ?? 0), 0) / totalVotes, votes: totalVotes, providers: ratings.length } : null }
}
