const base = process.env.BASE_URL || 'http://localhost:3100'
let cookie = ''
let passed = 0
async function check(name, path, options = {}) {
  const headers = { 'content-type': 'application/json', ...(options.headers || {}) }
  if (cookie) headers.cookie = cookie
  const response = await fetch(base + path, { ...options, headers })
  const setCookie = response.headers.get('set-cookie')
  if (setCookie) cookie = setCookie.split(';')[0]
  const data = await response.json()
  if (!response.ok) throw new Error(`${name}: ${response.status} ${JSON.stringify(data)}`)
  console.log(`PASS ${name}`)
  passed++
  return data
}
try {
  const username = `smoke_${Date.now()}`
  await check('register', '/api/auth/register', { method: 'POST', body: JSON.stringify({ username, password: 'secret6' }) })
  await check('me', '/api/auth/me')
  await check('library add', '/api/library', { method: 'POST', body: JSON.stringify({ itemId: 'smoke-item', status: 'want' }) })
  await check('watch', '/api/watch', { method: 'POST', body: JSON.stringify({ itemId: 'smoke-item', source: 'smoke' }) })
  await check('feedback', '/api/feedback', { method: 'POST', body: JSON.stringify({ itemId: 'smoke-item', signal: 'like' }) })
  await check('history', '/api/history')
  await check('prefs put', '/api/prefs', { method: 'PUT', body: JSON.stringify({ genre: 'drama' }) })
  await check('prefs get', '/api/prefs')
  await check('logout', '/api/auth/logout', { method: 'POST' })
  console.log(`PASS smoke complete (${passed} checks)`)
} catch (error) {
  console.error(`FAIL ${error.message}`)
  process.exitCode = 1
}
