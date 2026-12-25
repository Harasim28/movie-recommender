#!/usr/bin/env node
// Прогрев демо-базы: юзер demo/demo с библиотекой, историей и сигналами.
//   node scripts/seed-demo.mjs          # создать/обновить демо-юзера
//   node scripts/seed-demo.mjs --reset  # снести его данные перед посевом
// База: web/data/kinovektor.sqlite (как у Nuxt-сервера, cwd = web/).
import { randomBytes, scryptSync } from 'node:crypto'
import { mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'

const USER = process.env.DEMO_USER ?? 'demo'
const PASS = process.env.DEMO_PASS ?? 'demo'
const RESET = process.argv.includes('--reset')

const dbPath = join(process.cwd(), 'web', 'data', 'kinovektor.sqlite')
mkdirSync(dirname(dbPath), { recursive: true })
const db = new DatabaseSync(dbPath)
db.exec('PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;')
db.exec(`
  CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS library (user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, item_id TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('want','watching','watched')), added_at TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(user_id, item_id));
  CREATE TABLE IF NOT EXISTS watch_events (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, item_id TEXT NOT NULL, source TEXT, watched_at TEXT NOT NULL, UNIQUE(user_id,item_id,watched_at));
  CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, item_id TEXT NOT NULL, signal TEXT NOT NULL CHECK(signal IN ('like','dislike','skip')), created_at TEXT NOT NULL, UNIQUE(user_id,item_id,signal));
  CREATE TABLE IF NOT EXISTS prefs (user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, json TEXT NOT NULL, updated_at TEXT NOT NULL);
`)

function hashPassword(password) {
  const salt = randomBytes(8).toString('hex')
  return `${salt}:${scryptSync(password, salt, 64).toString('hex')}`
}

const now = new Date().toISOString()
const day = (back) => new Date(Date.now() - back * 86400000).toISOString()

const row = db.prepare('SELECT id FROM users WHERE username = ?').get(USER)
let userId = row?.id
if (userId) {
  db.prepare('UPDATE users SET password_hash = ? WHERE id = ?').run(hashPassword(PASS), userId)
} else {
  const info = db.prepare('INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)')
    .run(USER, hashPassword(PASS), now)
  userId = Number(info.lastInsertRowid)
}

if (RESET) {
  db.prepare('DELETE FROM library WHERE user_id = ?').run(userId)
  db.prepare('DELETE FROM watch_events WHERE user_id = ?').run(userId)
  db.prepare('DELETE FROM feedback WHERE user_id = ?').run(userId)
}

// Библиотека: то, что в карточках выглядит живым (все id есть в витрине каталога)
const library = [
  ['interstellar', 'watched', 40],
  ['matrix', 'watched', 32],
  ['inception', 'watched', 21],
  ['dark-knight', 'watched', 14],
  ['lotr-return', 'watching', 6],
  ['dune-2021', 'want', 4],
  ['arrival', 'want', 3],
  ['the-boys', 'want', 2]
]

// История: 6 просмотров за две недели
const watched = [
  ['interstellar', 12], ['matrix', 10], ['inception', 8],
  ['dark-knight', 5], ['lotr-fellowship', 3], ['goodfellas', 1]
]

// Сигналы: лайки двигают витрину, пара дизлайков отсекает лишнее
const liked = ['interstellar', 'matrix', 'inception', 'arrival', 'dune-2021']
const disliked = ['psycho', 'back-future']

const prefs = {
  genres: ['фантастика', 'драма', 'триллер'],
  moods: ['умное', 'напряжённое'],
  keywords: ['космос', 'антиутопия'],
  minRating: 6,
  eraBias: 10,
  likedIds: ['interstellar', 'matrix', 'inception'],
  customMood: ''
}

const insLib = db.prepare(`INSERT INTO library(user_id,item_id,status,added_at,updated_at) VALUES(?,?,?,?,?)
  ON CONFLICT(user_id,item_id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at`)
for (const [id, status, back] of library) insLib.run(userId, id, status, day(back), day(back))

const insWatch = db.prepare(`INSERT OR IGNORE INTO watch_events(user_id,item_id,source,watched_at) VALUES(?,?,?,?)`)
for (const [id, back] of watched) insWatch.run(userId, id, 'demo', day(back))

const insFb = db.prepare(`INSERT OR IGNORE INTO feedback(user_id,item_id,signal,created_at) VALUES(?,?,?,?)`)
for (const id of liked) insFb.run(userId, id, 'like', day(7))
for (const id of disliked) insFb.run(userId, id, 'dislike', day(7))

db.prepare(`INSERT INTO prefs(user_id,json,updated_at) VALUES(?,?,?)
  ON CONFLICT(user_id) DO UPDATE SET json=excluded.json, updated_at=excluded.updated_at`)
  .run(userId, JSON.stringify(prefs), now)

const stats = {
  'библиотека': db.prepare('SELECT COUNT(*) AS n FROM library WHERE user_id = ?').get(userId).n,
  'история': db.prepare('SELECT COUNT(*) AS n FROM watch_events WHERE user_id = ?').get(userId).n,
  'сигналы': db.prepare('SELECT COUNT(*) AS n FROM feedback WHERE user_id = ?').get(userId).n
}
console.log(`демо-юзер ${USER}/${PASS} (id ${userId}) в ${dbPath}`)
console.log(JSON.stringify(stats))
