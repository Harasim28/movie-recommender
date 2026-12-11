const base = process.env.BASE_URL || 'http://localhost:3100'
let cookie = ''
let passed = 0
async function check(name, path, options = {}) {
  const headers = { 'content-type': 'application/json', ...(options.headers || {}) }
  if (cookie) headers.cookie = cookie
  const response = await fetch(base + path, { ...options, headers })
  const setCookie = response.headers.get('set-cookie')
  if (setCookie) cookie = setCookie.split(';')[0]
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(`${name}: ${response.status} ${JSON.stringify(data)}`)
  console.log(`PASS ${name}`)
  passed++
  return data
}

try {
  const username = `full_${Date.now()}`
  await check('register', '/api/auth/register', { method: 'POST', body: JSON.stringify({ username, password: 'secret6' }) })

  const cold = await check('cold start recs', '/api/recs', { method: 'POST', body: JSON.stringify({ limit: 3 }) })
  if (!cold.items?.length) throw new Error('cold start: пустая выдача')
  if (!cold.items.every(i => i.itemId.startsWith('ml:'))) throw new Error('cold start: не ml id')

  await check('like ml:541', '/api/feedback', { method: 'POST', body: JSON.stringify({ itemId: 'ml:541', signal: 'like' }) })

  const recs = await check('profile recs', '/api/recs', { method: 'POST', body: JSON.stringify({ limit: 6 }) })
  if (recs.items.length !== 6) throw new Error(`profile recs: ожидалось 6, получено ${recs.items.length}`)
  if (!recs.items.every(i => i.movieLensId && i.title)) throw new Error('profile recs: нет title/movieLensId')

  // Регрессия: главная всегда шлёт prefs, а /recommend/by-profile отдаёт genres строкой.
  const withPrefs = await check('profile recs with prefs', '/api/recs', { method: 'POST', body: JSON.stringify({ limit: 6, prefs: { genres: ['фантастика', 'триллер'], moods: ['умное'], keywords: [], customMood: '', minRating: 7, eraBias: 40 } }) })
  if (withPrefs.items.length < 1) throw new Error('profile recs with prefs: пустая выдача')
  if (!withPrefs.items.every(i => Array.isArray(i.genres))) throw new Error('profile recs with prefs: genres не массив')

  // Дефолтные фильтры главной + витринный лайк: раньше давало 0 карточек.
  const lotr = await check('profile recs lotr-return', '/api/recs', { method: 'POST', body: JSON.stringify({ likedIds: ['lotr-return'], limit: 9, prefs: { genres: ['фантастика', 'триллер'], moods: ['умное'], keywords: [], customMood: '', minRating: 7, eraBias: 40 } }) })
  if (lotr.items.length < 3) throw new Error(`lotr-return: пустая выдача (${lotr.items.length})`)
  const coconut = await check('profile recs coconut', '/api/recs', { method: 'POST', body: JSON.stringify({ likedIds: ['coconut'], limit: 9, prefs: { genres: ['фантастика', 'триллер'], moods: ['умное'], keywords: [], customMood: '', minRating: 7, eraBias: 40 } }) })
  if (coconut.items.length < 3) throw new Error(`coconut: пустая выдача (${coconut.items.length})`)

  // 42 витринных тайтла не имеют соответствия в MovieLens — библиотека
  // должна показывать их название, а не технический слаг.
  const batch = await check('items-batch catalog slug', '/api/items-batch?ids=breaking-bad,cat:matrix')
  if (!batch.items?.[0]?.title || !batch.items?.[0]?.posterUrl) throw new Error('items-batch: витринный id без названия/постера')
  const posterResponse = await fetch(`${base}${batch.items[0].posterUrl}`, { method: 'HEAD' })
  if (posterResponse.status !== 200) throw new Error(`items-batch: постер ${batch.items[0].posterUrl} отдаёт ${posterResponse.status}`)

  const surprise = await check('surprise', '/api/surprise', { method: 'POST' })
  if (!surprise.item?.movieLensId) throw new Error('surprise: пустой item')

  const poster = await fetch(`${base}/api/ml-poster/541`, { headers: cookie ? { cookie } : {} })
  if ([200, 302].includes(poster.status)) console.log('PASS ml-poster 541')
  else if (poster.status === 404) console.log('SKIP ml-poster 541 (TMDB/tor недоступен)')
  else throw new Error(`ml-poster: ${poster.status}`)

  const catalogLiked = await check('catalog id recs', '/api/recs', { method: 'POST', body: JSON.stringify({ likedIds: ['matrix'], limit: 3 }) })
  if (!catalogLiked.items?.length) throw new Error('catalog id: пустая выдача')

  await check('logout', '/api/auth/logout', { method: 'POST' })
  console.log(`PASS fullcatalog smoke (${passed + 1} checks)`)
} catch (error) {
  console.error(`FAIL ${error.message}`)
  process.exitCode = 1
}
