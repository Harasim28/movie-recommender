import { resolveMeta } from '../../utils/ratings'

export default defineEventHandler(async (event) => {
  const itemId = getRouterParam(event, 'itemId') ?? ''
  const result = await resolveMeta(itemId)
  if (!result.item) return { itemId, tmdbId: null, kind: 'movie', runtimeMin: null, seasons: null, episodes: null, avgEpisodeMin: null, collection: null }
  return { itemId, tmdbId: result.tmdbId, ...result.meta }
})
