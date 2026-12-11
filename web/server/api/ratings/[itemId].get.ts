import { getRatings } from '../../utils/ratings'

export default defineEventHandler(async event => getRatings(getRouterParam(event, 'itemId') ?? ''))
