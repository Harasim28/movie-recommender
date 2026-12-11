import { getRatings } from '../../utils/ratings'
import { mlTitle } from '../../utils/ml-title'

export default defineEventHandler(async (event) => {
  const itemId = getRouterParam(event, 'itemId') ?? ''
  const override = itemId.startsWith('ml:') ? await mlTitle(event, itemId) : null
  return getRatings(itemId, override ?? undefined)
})
