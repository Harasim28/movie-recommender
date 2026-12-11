import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

interface CatalogMap { items: Record<string, number>, unmatched: string[] }
let cached: CatalogMap | undefined
function map(): CatalogMap {
  if (!cached) {
    try {
      const parsed = JSON.parse(readFileSync(resolve(process.cwd(), 'app/data/catalog-map.json'), 'utf8')) as Partial<CatalogMap>
      cached = { items: parsed.items ?? {}, unmatched: parsed.unmatched ?? [] }
    } catch { cached = { items: {}, unmatched: [] } }
  }
  return cached
}

export function resolveItemId(value: string): string {
  if (/^ml:\d+$/.test(value)) return value
  if (value.startsWith('cat:')) {
    const id = map().items[value.slice(4)]
    return typeof id === 'number' ? `ml:${id}` : value
  }
  const id = map().items[value]
  return typeof id === 'number' ? `ml:${id}` : value
}
export function movieLensId(value: string): number | null {
  const resolved = resolveItemId(value)
  const match = /^ml:(\d+)$/.exec(resolved)
  return match ? Number(match[1]) : null
}
export function catalogMovieMap() {
  return map().items
}
