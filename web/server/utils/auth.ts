import { createHash, randomBytes, scryptSync, timingSafeEqual } from 'node:crypto'
import type { H3Event } from 'h3'
import { createError, getCookie, setCookie } from 'h3'
import { getDb, now } from './db'

const SESSION_TTL = 30 * 24 * 60 * 60 * 1000
export const cookieName = 'kv_session'

export function hashPassword(password: string) {
  const salt = randomBytes(16).toString('hex')
  return `${salt}:${scryptSync(password, salt, 64).toString('hex')}`
}
export function verifyPassword(password: string, stored: string) {
  const [salt, hash] = stored.split(':')
  if (!salt || !hash) return false
  const actual = scryptSync(password, salt, 64)
  const expected = Buffer.from(hash, 'hex')
  return actual.length === expected.length && timingSafeEqual(actual, expected)
}
export function sessionCookie(event: H3Event, token: string, expires: Date) {
  setCookie(event, cookieName, token, { httpOnly: true, sameSite: 'lax', secure: process.env.NODE_ENV === 'production', path: '/', expires })
}
export function createSession(event: H3Event, userId: number) {
  const token = randomBytes(32).toString('base64url')
  const created = now()
  const expires = new Date(Date.now() + SESSION_TTL)
  getDb().prepare('INSERT INTO sessions(token,user_id,created_at,expires_at) VALUES(?,?,?,?)').run(token, userId, created, expires.toISOString())
  sessionCookie(event, token, expires)
}
export function requireUser(event: H3Event): number {
  const token = getCookie(event, cookieName)
  if (!token) throw createError({ statusCode: 401, data: { error: 'Authentication required' } })
  const row = getDb().prepare('SELECT user_id, expires_at FROM sessions WHERE token = ?').get(token) as { user_id: number, expires_at: string } | undefined
  if (!row || new Date(row.expires_at).getTime() <= Date.now()) {
    if (row) getDb().prepare('DELETE FROM sessions WHERE token = ?').run(token)
    throw createError({ statusCode: 401, data: { error: 'Authentication required' } })
  }
  return row.user_id
}
export function clearAuthSession(event: H3Event) {
  const token = getCookie(event, cookieName)
  if (token) getDb().prepare('DELETE FROM sessions WHERE token = ?').run(token)
  setCookie(event, cookieName, '', { httpOnly: true, sameSite: 'lax', path: '/', maxAge: 0 })
}
export function publicUser(row: { id: number, username: string, created_at: string }) {
  return { id: row.id, username: row.username, createdAt: row.created_at }
}
export const idHash = (value: string) => createHash('sha256').update(value).digest('hex')
