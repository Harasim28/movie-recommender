import { createError } from 'h3'
import { getDb, now } from '../../utils/db'
import { createSession, hashPassword, publicUser } from '../../utils/auth'
import { body, error } from '../../utils/validation'

export default defineEventHandler(async (event) => {
  const input = await body<{ username?: unknown, password?: unknown }>(event)
  if (typeof input?.username !== 'string' || !/^[a-zA-Z0-9_-]{3,32}$/.test(input.username)) error('Invalid username')
  if (typeof input?.password !== 'string' || input.password.length < 6) error('Invalid password')
  const db = getDb()
  const created = now()
  const username = input.username as string
  const password = input.password as string
  try {
    const result = db.prepare('INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)').run(username, hashPassword(password), created)
    createSession(event, Number(result.lastInsertRowid))
    return { user: publicUser({ id: Number(result.lastInsertRowid), username, created_at: created }) }
  } catch (e) {
    if (e instanceof Error && e.message.includes('UNIQUE')) throw createError({ statusCode: 409, data: { error: 'Username already exists' } })
    throw createError({ statusCode: 500, data: { error: 'Database error' } })
  }
})
