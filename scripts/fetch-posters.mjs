#!/usr/bin/env node
// Скачивает постеры для CATALOG в public/posters/<id>.jpg и пишет app/data/posters.ts.
// Источник: ru.wikipedia (list=search → pageimages с pilicense=any), fallback en.
// Запуск: node scripts/fetch-posters.mjs
import { execFileSync } from 'node:child_process'
import { mkdirSync, existsSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const ROOT = path.resolve(new URL('..', import.meta.url).pathname)
const POSTERS_DIR = path.join(ROOT, 'public', 'posters')
const UA = 'KinovektorPosterFetch/1.0 (local build script)'

const WIKI = lang => `https://${lang}.wikipedia.org`

function curlJson(url) {
  try {
    const out = execFileSync('curl', ['-sS', '--max-time', '40', '-A', UA, url], {
      encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore']
    })
    return JSON.parse(out)
  } catch {
    return null
  }
}

function sleep(ms) {
  return new Promise(r => setTimeout(r, ms))
}

// page title через list=search (прямой запрос titles= даёт пусто для постеров)
async function findPageTitle(lang, ruTitle, type, year) {
  const kind = type === 'сериал' ? 'сериал' : 'фильм'
  const q = encodeURIComponent(`${ruTitle} ${kind} ${year}`)
  const url = `${WIKI(lang)}/w/api.php?action=query&list=search&srsearch=${q}&format=json&srlimit=1`
  const data = curlJson(url)
  const hit = data?.query?.search?.[0]?.title
  if (!hit) return null
  await sleep(3000)
  // thumbnail через prop=pageimages; pilicense=any ОБЯЗАТЕЛЕН (default 'free' → пусто)
  const tUrl = `${WIKI(lang)}/w/api.php?action=query&prop=pageimages&pilicense=any&pithumbsize=450&format=json&titles=${encodeURIComponent(hit)}`
  const tdata = curlJson(tUrl)
  const pages = tdata?.query?.pages
  if (pages && typeof pages === 'object') {
    for (const p of Object.values(pages)) {
      if (p?.thumbnail?.source) return p.thumbnail.source
    }
  }
  return null
}

async function posterFor(item) {
  let src = await findPageTitle('ru', item.title, item.type, item.year)
  if (src) return src
  // en fallback — тем же list=search потоком
  src = await findPageTitle('en', item.title, item.type, item.year)
  return src
}

function download(url, dest) {
  try {
    execFileSync('curl', ['-sS', '-L', '--max-time', '30', '-A', UA, '-o', dest, url], {
      stdio: ['ignore', 'ignore', 'ignore']
    })
    return existsSync(dest) && readFileSync(dest).length > 5000
  } catch {
    return false
  }
}

const catalogSrc = readFileSync(path.join(ROOT, 'app/data/catalog.ts'), 'utf8')
const items = [...catalogSrc.matchAll(/\{ id: '([^']+)', title: '([^']+)', type: '([^']+)', year: (\d+)/g)]
  .map(m => ({ id: m[1], title: m[2], type: m[3], year: Number(m[4]) }))

mkdirSync(POSTERS_DIR, { recursive: true })

const ok = {}
const misses = []
for (const [i, item] of items.entries()) {
  const dest = path.join(POSTERS_DIR, `${item.id}.jpg`)
  if (existsSync(dest) && readFileSync(dest).length > 5000) {
    ok[item.id] = `/posters/${item.id}.jpg`
    console.log(`[${i + 1}/${items.length}] ${item.id}: уже есть, пропускаю`)
    continue
  }
  let src = await posterFor(item)
  if (!src) { // 1 повтор
    await sleep(3000)
    src = await posterFor(item)
  }
  if (src && download(src, dest)) {
    ok[item.id] = `/posters/${item.id}.jpg`
    console.log(`[${i + 1}/${items.length}] ${item.id}: OK (${src})`)
  } else {
    misses.push(item)
    console.log(`[${i + 1}/${items.length}] ${item.id}: MISS`)
  }
  await sleep(3000)
}

const lines = [
  '// Сгенерировано scripts/fetch-posters.mjs — только успешные загрузки.',
  '// Реальные постеры — ассеты сборки, никаких внешних вызовов в рантайме.',
  'export const POSTERS: Record<string, string> = {',
  ...Object.keys(ok).sort().map(id => `  '${id}': '${ok[id]}'`).join(',\n').split('\n'),
  '}'
]
writeFileSync(path.join(ROOT, 'app/data/posters.ts'), `${lines.join('\n')}\n`)

console.log(`\nИтого: ${Object.keys(ok).length}/${items.length} постеров скачано`)
if (misses.length) console.log(`Пропуски: ${misses.map(m => `${m.id} (${m.title})`).join(', ')}`)
