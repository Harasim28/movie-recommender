#!/usr/bin/env node
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const root = new URL('..', import.meta.url).pathname
const source = readFileSync(join(root, 'app/data/catalog.ts'), 'utf8')
const ids = [...source.matchAll(/id: '([^']+)'/g)].map(match => match[1])
const base = process.env.BASE_URL ?? 'http://localhost:3100'
let resolved = 0
const unresolved = []
for (const id of ids) {
  try {
    const response = await fetch(`${base}/api/meta/${id}`)
    const meta = await response.json()
    const tmdbId = meta.tmdbId ?? null
    if (tmdbId) resolved++
    else unresolved.push(id)
    console.log(`${id} → ${tmdbId ?? 'null'}, ${meta.kind}, ${JSON.stringify(meta)}`)
  } catch {
    unresolved.push(id)
    console.log(`${id} → null, unavailable`)
  }
}
console.log(`SUMMARY resolved=${resolved} null=${unresolved.length}`)
console.log(`NULL: ${unresolved.join(', ') || 'none'}`)
