import { tmdbImage } from '~~/server/utils/tmdb'

// Прокси постеров TMDB: из этой сети image.tmdb.org доступен только через tor,
// поэтому картинку забирает сервер и раздаёт с локального адреса (с дисковым кэшем).
export default defineEventHandler(async (event) => {
  const query = getQuery(event)
  const path = typeof query.p === 'string' ? query.p : ''
  const size = typeof query.s === 'string' ? query.s : 'w500'

  const data = await tmdbImage(path, size)
  if (!data) {
    throw createError({ statusCode: 404, statusMessage: 'постер недоступен' })
  }

  setHeader(event, 'content-type', 'image/jpeg')
  setHeader(event, 'cache-control', 'public, max-age=2592000, immutable')
  return data
})
