import { createError, readBody } from 'h3'

export const statuses = ['want', 'watching', 'watched'] as const
export const signals = ['like', 'dislike', 'skip'] as const
export async function body<T>(event: Parameters<typeof readBody>[0]): Promise<T> {
  return await readBody<T>(event)
}
export function itemId(value: unknown): string {
  if (typeof value !== 'string' || value.length < 1 || value.length > 64) throw createError({ statusCode: 400, data: { error: 'Invalid itemId' } })
  return value
}
export function oneOf<T extends string>(value: unknown, values: readonly T[], name: string): T {
  if (typeof value !== 'string' || !values.includes(value as T)) throw createError({ statusCode: 400, data: { error: `Invalid ${name}` } })
  return value as T
}
export function error(message: string, statusCode = 400) {
  throw createError({ statusCode, data: { error: message } })
}
