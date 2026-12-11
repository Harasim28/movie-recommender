#!/usr/bin/env node
import { readFileSync, existsSync } from 'node:fs'
import { join } from 'node:path'

const root = new URL('..', import.meta.url).pathname
const ids = [...readFileSync(join(root, 'app/data/catalog.ts'), 'utf8').matchAll(/id: '([^']+)'/g)].map(match => match[1])
const base = process.env.BASE_URL ?? 'http://localhost:3100'
const failures = []
for (const id of ['matrix', 'breaking-bad', 'arrival-ser']) {
  const ratings = await (await fetch(`${base}/api/ratings/${id}`)).json()
  const meta = await (await fetch(`${base}/api/meta/${id}`)).json()
  if (!Array.isArray(ratings.ratings) || !('average' in ratings)) failures.push(`${id}: ratings contract`)
  if (meta.itemId !== id) failures.push(`${id}: itemId`)
  if (meta.tmdbId == null) failures.push(`${id}: tmdbId is null`)
  if (meta.kind === 'movie' && !(meta.runtimeMin > 0)) failures.push(`${id}: runtimeMin`)
  if (meta.kind === 'series' && (!(meta.seasons > 0) || !(meta.episodes > 0) || !(meta.avgEpisodeMin > 0))) failures.push(`${id}: series fields`)
  if (id === 'matrix' && !(meta.collection?.parts?.length > 0)) failures.push('matrix: collection.parts empty')
}
const missing = ids.filter(id => !existsSync(join(root, `public/posters/${id}.jpg`)))
if (missing.length) failures.push(`posters missing: ${missing.join(',')}`)
if (!failures.length) console.log('PASS ratings=3 meta=3 posters=78')
else {
  console.log('FAIL')
  for (const failure of failures) console.log(` - ${failure}`)
  process.exitCode = 1
}
