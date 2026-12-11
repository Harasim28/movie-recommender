import { createError } from 'h3'
import { getDb } from '../../utils/db'
import { createSession, publicUser, verifyPassword } from '../../utils/auth'
import { body, error } from '../../utils/validation'

export default defineEventHandler(async (event) => {
  const input = await body<{ username?: unknown, password?: unknown }>(event)
  if (typeof input?.username !== 'string' || typeof input.password !== 'string') error('Invalid credentials')
  const username = input.username as string
  const password = input.password as string
  const row = getDb().prepare('SELECT id, username, password_hash, created_at FROM users WHERE username = ?').get(username) as { id: number, username: string, password_hash: string, created_at: string } | undefined
  if (!row || !verifyPassword(password, row.password_hash)) throw createError({ statusCode: 401, data: { error: 'Invalid credentials' } })
  createSession(event, row.id)
  return { user: publicUser(row) }
})
