#!/usr/bin/env node
// Быстрая проверка живого демо «Киновектора»: API, фронт и витрина.
//   node scripts/demo-smoke.mjs
// Коды выхода: 0 — всё хорошо, 1 — есть проблемы.
import { readFile } from 'node:fs/promises'

const API = process.env.API_URL ?? 'http://127.0.0.1:8000'
const WEB = process.env.WEB_URL ?? 'http://127.0.0.1:3000'

const problems = []
const ok = []

async function check(name, fn) {
  try {
    const note = await fn()
    ok.push(`${name}: ${note ?? 'ok'}`)
  } catch (error) {
    problems.push(`${name}: ${error instanceof Error ? error.message : String(error)}`)
  }
}

const get = async (url, init) => {
  const res = await fetch(url, { signal: AbortSignal.timeout(20000), ...init })
  return res
}

await check('API /health', async () => {
  const res = await get(`${API}/health`)
  if (res.status !== 200) throw new Error(`HTTP ${res.status}`)
  return 'HTTP 200'
})

await check('API /items/1', async () => {
  const res = await get(`${API}/items/1`)
  if (res.status !== 200) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data?.title ? `«${data.title}»` : 'пусто'
})

await check('фронт /', async () => {
  const res = await get(`${WEB}/`)
  if (res.status !== 200) throw new Error(`HTTP ${res.status}`)
  const html = await res.text()
  if (!html.includes('КиноВектор')) throw new Error('на странице нет заголовка приложения')
  return 'HTTP 200'
})

await check('фронт /api/recs', async () => {
  const res = await get(`${WEB}/api/recs`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      likedIds: [],
      limit: 3,
      prefs: { genres: ['фантастика'], moods: [], keywords: [], customMood: '', minRating: 1, eraBias: 0 }
    })
  })
  if (res.status !== 200) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  const n = Array.isArray(data?.items) ? data.items.length : 0
  if (!n) throw new Error('пустая выдача подбора')
  return `${n} карточки`
})

await check('витрина на диске', async () => {
  const count = async file => {
    const src = await readFile(file, 'utf8')
    return (src.match(/\bid: '/g) || []).length
  }
  const manual = await count('web/app/data/catalog.ts')
  const generated = await count('web/app/data/catalog.gen.ts')
  const total = manual + generated
  if (total < 1500) throw new Error(`в каталоге всего ${total} тайтлов, ждём ~1537`)
  return `${total} тайтлов (${manual} ручных + ${generated} сгенерированных)`
})

for (const line of ok) console.log(`  ok   ${line}`)
for (const line of problems) console.log(`  FAIL ${line}`)
console.log(problems.length ? `\nпроблем: ${problems.length}` : '\nдемо живо')
process.exit(problems.length ? 1 : 0)
