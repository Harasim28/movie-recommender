import { mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'

const databasePath = join(process.cwd(), 'data', 'kinovektor.sqlite')
let database: DatabaseSync | undefined

export function getDb(): DatabaseSync {
  if (!database) {
    mkdirSync(dirname(databasePath), { recursive: true })
    database = new DatabaseSync(databasePath)
    database.exec('PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;')
    database.exec(`
      CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS library (user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, item_id TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('want','watching','watched')), added_at TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(user_id, item_id));
      CREATE TABLE IF NOT EXISTS watch_events (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, item_id TEXT NOT NULL, source TEXT, watched_at TEXT NOT NULL, UNIQUE(user_id,item_id,watched_at));
      CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, item_id TEXT NOT NULL, signal TEXT NOT NULL CHECK(signal IN ('like','dislike','skip')), created_at TEXT NOT NULL, UNIQUE(user_id,item_id,signal));
      CREATE TABLE IF NOT EXISTS prefs (user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, json TEXT NOT NULL, updated_at TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions(user_id);
      CREATE INDEX IF NOT EXISTS history_user_idx ON watch_events(user_id, watched_at DESC);
      CREATE TABLE IF NOT EXISTS ratings_cache (item_id TEXT NOT NULL, provider TEXT NOT NULL, score REAL NOT NULL, votes INTEGER, url TEXT, fetched_at TEXT NOT NULL, PRIMARY KEY(item_id, provider));
      CREATE TABLE IF NOT EXISTS meta_cache (item_id TEXT PRIMARY KEY, tmdb_id INTEGER, json TEXT NOT NULL, updated_at TEXT NOT NULL);
    `)
  }
  return database
}

export function now() {
  return new Date().toISOString()
}
export function transaction<T>(fn: () => T): T {
  const db = getDb()
  db.exec('BEGIN')
  try {
    const result = fn()
    db.exec('COMMIT')
    return result
  } catch (error) {
    db.exec('ROLLBACK')
    throw error
  }
}
