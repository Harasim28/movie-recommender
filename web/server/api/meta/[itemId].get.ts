import { resolveMeta } from '../../utils/ratings'
import { mlTitle } from '../../utils/ml-title'

export default defineEventHandler(async (event) => {
  const itemId = getRouterParam(event, 'itemId') ?? ''
  const override = itemId.startsWith('ml:') ? await mlTitle(event, itemId) : null
  const result = await resolveMeta(itemId, override ?? undefined)
  if (!result.item) return { itemId, tmdbId: null, kind: 'movie', overview: '', runtimeMin: null, seasons: null, episodes: null, avgEpisodeMin: null, collection: null }
  return { itemId, tmdbId: result.tmdbId, ...result.meta }
})
