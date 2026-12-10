import { appendFileSync, mkdirSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { CATALOG } from '~~/app/data/catalog'
import type { Title } from '~~/app/data/catalog'

// Чат-консультант по фильмам. Модель видит весь каталог витрины (78 тайтлов) в
// системном промпте и может звать три инструмента бэкенда, чтобы уйти за пределы витрины.
// Протокол ответа жёсткий: JSON с фазой — фронт по нему решает, рисовать кнопки или карточки.

interface ChatMessage {
  role: 'system' | 'user' | 'assistant' | 'tool'
  content: string
  tool_calls?: unknown
}

interface ToolCall {
  function: { name: string, arguments: Record<string, unknown> | string }
}

interface OllamaMessage {
  role: string
  content?: string
  tool_calls?: ToolCall[]
}

interface BackendItem {
  item_id: number
  title: string
  year: number | null
  genres: string | null
  score?: number
}

const MAX_TOOL_STEPS = 4
const MODEL_TIMEOUT_MS = 30000
const HISTORY_LIMIT = 8

function catalogLine(item: Title): string {
  const desc = item.desc.length > 70 ? `${item.desc.slice(0, 70)}…` : item.desc
  return `${item.id} | ${item.title} (${item.enTitle ? `${item.enTitle}, ` : ''}${item.year}, ${item.type}) | ${item.rating} | ${item.genres.join(', ')} | ${item.moods.join(', ')} | ${desc}`
}

function systemPrompt(likedIds: string[]): string {
  const catalog = CATALOG.map(catalogLine).join('\n')
  const liked = likedIds
    .map(id => CATALOG.find(item => item.id === id))
    .filter((item): item is Title => Boolean(item))
    .map(item => `${item.title} (${item.year})`)

  return `Ты — КиноВектор, консультант по фильмам. Говоришь по-русски, коротко и по делу.

КАК ВЕСТИ ДИАЛОГ
- Вопросы — только в начале и только когда без них выбор реально не сделать. Максимум два вопроса за весь диалог, оба в первой или второй реплике.
- Если пользователь уже назвал два и более признака (настроение, формат фильм/сериал, время, компания, что смотрел) — отвечай рекомендациями, ничего не спрашивая.
- Если пользователь просит варианты («а ещё», «покажи», «давай», «не то») — сразу рекомендации, без вопросов.
- Если фильмы по теме выше порога кончились и ты берёшь другие жанры — скажи это прямо («детективов выше 8.5 больше нет, вот лучшие по рейтингу вообще»), не выдавай смену жанра за продолжение темы.
- Не повторяй вопрос, который уже задавал, и не спрашивай то, что уже сказано в лайках или предыдущих репликах.
- «Не знаю», «просто покажи» — рекомендации сразу, а в note предложи уточнить.
- Отказы запоминай: то, что пользователь отверг, больше не предлагай.

РЕКОМЕНДАЦИИ
- Предлагай 3 варианта, каждый с одной короткой строкой «почему тебе» — только по реальным данным каталога (жанры, настроение, год, рейтинг, описание).
- Фильмы бери из каталога (id из списка ниже). Если в каталоге нет подходящего — позови search_movies, выбери из выдачи 2-3 фильма и верни их в recs полем item (числовой item_id) — карточку с постером и русским описанием сайт подтянет сам.
- Не выдумывай факты: актёров, награды, годы, сюжет. Если данных нет — так и скажи.

ИНСТРУМЕНТЫ
- similar(item_id, k) — «ещё такого же»: близкие фильмы из библиотеки MovieLens.
- search_movies(query, genre, year_from, min_rating, k) — поиск по 9742 фильмам MovieLens (там же, где каталог).
- item(item_id) — карточка фильма из библиотеки.
Инструменты нужны редко: каталог витрины уже перед тобой.

ФОРМАТ ОТВЕТА — строго один JSON-объект, без markdown и без текста вокруг:
фаза вопросов: {"phase":"ask","text":"<короткая реплика>","questions":["<вопрос>"],"presets":["<быстрый ответ 1>","<быстрый ответ 2>","<быстрый ответ 3>"]}
фаза рекомендаций: {"phase":"recommend","text":"<1-2 предложения>","recs":[{"id":"<id из каталога, если фильм оттуда>","why":"<почему тебе>"}],"note":"<что уточнить, если не то>"}
для фильма вне каталога вместо id используй «item»: {"item":12345,"why":"..."} — можно смешивать в одном массиве.

Пользователь уже лайкнул: ${liked.length ? liked.join(', ') : 'ничего'}.

КАТАЛОГ (id | тайтл | рейтинг | жанры | настроения | описание):
${catalog}`
}

const TOOLS = [
  {
    type: 'function',
    function: {
      name: 'similar',
      description: 'Похожие фильмы из библиотеки MovieLens по одному или нескольким item_id',
      parameters: {
        type: 'object',
        properties: {
          item_ids: { type: 'array', items: { type: 'integer' }, description: 'item_id фильмов' },
          k: { type: 'integer', description: 'сколько вернуть, по умолчанию 8' }
        },
        required: ['item_ids']
      }
    }
  },
  {
    type: 'function',
    function: {
      name: 'search_movies',
      description: 'Поиск фильмов в библиотеке MovieLens по названию, жанру, году и рейтингу',
      parameters: {
        type: 'object',
        properties: {
          query: { type: 'string', description: 'часть названия, можно пусто' },
          genre: { type: 'string', description: 'жанр на английском: Action, Comedy, Sci-Fi, Animation…' },
          year_from: { type: 'integer' },
          min_rating: { type: 'number', description: 'минимальная средняя оценка MovieLens, 0..5' },
          k: { type: 'integer', description: 'сколько вернуть, по умолчанию 10' }
        }
      }
    }
  },
  {
    type: 'function',
    function: {
      name: 'catalog_filter',
      description: 'Отфильтровать каталог витрины (78 тайтлов) по рейтингу, году, жанру и настроению; исключает уже показанные',
      parameters: {
        type: 'object',
        properties: {
          min_rating: { type: 'number', description: 'минимальный рейтинг, например 8.0' },
          year_from: { type: 'integer' },
          genre: { type: 'string', description: 'жанр по-русски: фантастика, детектив, комедия…' },
          mood: { type: 'string', description: 'настроение: лёгкое, мрачное, умное…' },
          exclude_ids: { type: 'array', items: { type: 'string' }, description: 'id, которые уже показывали' },
          k: { type: 'integer' }
        }
      }
    }
  },
  {
    type: 'function',
    function: {
      name: 'item',
      description: 'Карточка фильма из библиотеки по item_id',
      parameters: {
        type: 'object',
        properties: { item_id: { type: 'integer' } },
        required: ['item_id']
      }
    }
  }
]

function parseArgs(toolCall: ToolCall): Record<string, unknown> {
  const args = toolCall.function.arguments
  if (typeof args === 'string') {
    try {
      return JSON.parse(args) as Record<string, unknown>
    } catch {
      return {}
    }
  }
  return args ?? {}
}

async function runTool(name: string, args: Record<string, unknown>, apiBase: string): Promise<unknown> {
  const num = (value: unknown, fallback: number) => (Number.isFinite(Number(value)) ? Number(value) : fallback)
  const str = (value: unknown) => (typeof value === 'string' ? value : '')

  if (name === 'similar') {
    const ids = Array.isArray(args.item_ids) ? args.item_ids.map(Number).filter(Number.isFinite) : []
    if (ids.length === 0) return { error: 'item_ids пуст' }
    return await $fetch(`${apiBase}/recommend/by-profile`, {
      method: 'POST',
      body: { liked_item_ids: ids.slice(0, 10), k: Math.min(num(args.k, 8), 20) }
    })
  }

  if (name === 'search_movies') {
    return await $fetch(`${apiBase}/items`, {
      query: {
        query: str(args.query),
        genre: str(args.genre) || undefined,
        year_from: args.year_from ? num(args.year_from, 0) : undefined,
        min_rating: args.min_rating ? num(args.min_rating, 0) : undefined,
        limit: Math.min(num(args.k, 10), 25),
        order: 'popularity'
      }
    })
  }

  if (name === 'catalog_filter') {
    const exclude = new Set(Array.isArray(args.exclude_ids) ? args.exclude_ids.map(String) : [])
    const minRating = num(args.min_rating, 0)
    const yearFrom = num(args.year_from, 0)
    const genre = str(args.genre).toLowerCase()
    const mood = str(args.mood).toLowerCase()
    const picked = CATALOG
      .filter(item => !exclude.has(item.id))
      .filter(item => item.rating >= minRating)
      .filter(item => yearFrom <= 0 || item.year >= yearFrom)
      .filter(item => !genre || item.genres.some(g => g.toLowerCase().includes(genre)))
      .filter(item => !mood || item.moods.some(m => m.toLowerCase().includes(mood)))
      .sort((a, b) => b.rating - a.rating || b.year - a.year)
      .slice(0, Math.min(num(args.k, 8), 12))
      .map(item => ({ id: item.id, title: item.title, year: item.year, rating: item.rating, genres: item.genres, moods: item.moods }))
    return { items: picked, count: picked.length, max_rating_shown: Math.max(0, ...picked.map(item => item.rating)) }
  }

  if (name === 'item') {
    return await $fetch<BackendItem>(`${apiBase}/items/${num(args.item_id, 0)}`).catch(() => ({ error: 'не найдено' }))
  }

  return { error: `неизвестный инструмент ${name}` }
}

function extractJson(raw: string): Record<string, unknown> | null {
  const trimmed = raw.trim().replace(/^```(?:json)?\s*/i, '').replace(/```$/, '')
  const start = trimmed.indexOf('{')
  const end = trimmed.lastIndexOf('}')
  if (start === -1 || end <= start) return null
  try {
    return JSON.parse(trimmed.slice(start, end + 1)) as Record<string, unknown>
  } catch {
    return null
  }
}

// Транскрипты диалогов для разбора качества: CHAT_LOG=0 выключает.
function logTurn(entry: Record<string, unknown>) {
  try {
    const dir = join(homedir(), 'AI', 'logs')
    mkdirSync(dir, { recursive: true })
    appendFileSync(join(dir, 'kinovector-chat.jsonl'), `${JSON.stringify({ ts: new Date().toISOString(), ...entry })}\n`, 'utf-8')
  } catch {
    // лог не должен ломать чат
  }
}

export default defineEventHandler(async (event) => {
  const body = await readBody<{
    message?: string
    history?: { role: 'user' | 'assistant', content: string, recs?: string[] }[]
    likedIds?: string[]
  }>(event)
  const message = typeof body?.message === 'string' ? body.message.trim() : ''
  if (!message) {
    throw createError({ statusCode: 400, statusMessage: 'пустое сообщение' })
  }

  const config = useRuntimeConfig(event)
  const apiKey = String(config.ollamaKey || '')
  const apiBase = String(config.movieApi).replace(/\/+$/, '')
  const chatBase = String(config.ollamaBase).replace(/\/+$/, '')
  const model = String(config.chatModel)

  if (!apiKey) {
    return { phase: 'error', text: 'Не настроен ключ Ollama Cloud: положите OLLAMA_API_KEY в .env на сервере.' }
  }

  const history = Array.isArray(body?.history) ? body.history.slice(-HISTORY_LIMIT) : []
  const likedIds = Array.isArray(body?.likedIds) ? body.likedIds.filter(id => typeof id === 'string') : []

  const startedAt = Date.now()
  const messages: ChatMessage[] = [{ role: 'system', content: systemPrompt(likedIds) }]
  for (const turn of history) {
    if ((turn.role === 'user' || turn.role === 'assistant') && typeof turn.content === 'string') {
      // Без этой строки модель не знает, что уже показывала, и повторяется.
      const shown = Array.isArray(turn.recs)
        ? turn.recs
            .map((id) => {
              const item = CATALOG.find(title => title.id === id)
              if (item) return `${id} (${item.title}, ★${item.rating})`
              // Фильм вне витрины помечаем item:<id>, чтобы модель не предлагала его снова.
              return id.startsWith('item:') ? id : null
            })
            .filter((entry): entry is string => entry !== null)
        : []
      const suffix = shown.length > 0 ? `\n[показано карточками: ${shown.join('; ')}]` : ''
      messages.push({ role: turn.role, content: `${turn.content.slice(0, 2000)}${suffix}` })
    }
  }
  messages.push({ role: 'user', content: message.slice(0, 2000) })

  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), MODEL_TIMEOUT_MS)

  try {
    let raw = ''
    for (let step = 0; step < MAX_TOOL_STEPS; step += 1) {
      const response = await $fetch<{ message: OllamaMessage }>(`${chatBase}/api/chat`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${apiKey}` },
        body: {
          model,
          messages,
          tools: TOOLS,
          stream: false,
          // thinking у v4.1-flash включается отдельным флагом; нам он не нужен — только задержка.
          think: false,
          options: { temperature: 0.5, num_predict: 800 }
        },
        signal: controller.signal
      })

      const reply = response.message ?? { role: 'assistant', content: '' }
      if (Array.isArray(reply.tool_calls) && reply.tool_calls.length > 0) {
        messages.push({ role: 'assistant', content: reply.content ?? '', tool_calls: reply.tool_calls })
        for (const call of reply.tool_calls) {
          const result = await runTool(call.function?.name ?? '', parseArgs(call), apiBase).catch((error: unknown) => ({
            error: error instanceof Error ? error.message : 'ошибка инструмента'
          }))
          messages.push({ role: 'tool', content: JSON.stringify(result).slice(0, 4000) })
        }
        continue
      }

      raw = reply.content ?? ''
      break
    }
    logTurn({
      kind: 'turn',
      model,
      message,
      historyTurns: history.length,
      likedIds,
      toolCalls: messages.filter(item => item.role === 'tool').length,
      latencyMs: Date.now() - startedAt,
      raw: raw.slice(0, 4000)
    })

    const parsed = extractJson(raw)
    if (!parsed) {
      return { phase: 'text', text: raw.trim() || 'Не получилось сформулировать ответ, попробуйте ещё раз.' }
    }

    const phase = parsed.phase === 'recommend' ? 'recommend' : parsed.phase === 'ask' ? 'ask' : 'text'
    const recsRaw = Array.isArray(parsed.recs) ? parsed.recs : []
    const recs = recsRaw
      .map((entry) => {
        const record = entry as { id?: unknown, item?: unknown, why?: unknown }
        const why = typeof record.why === 'string' ? record.why : ''
        const catalogId = typeof record.id === 'string' ? record.id : ''
        if (catalogId && CATALOG.some(title => title.id === catalogId)) {
          return { kind: 'catalog' as const, id: catalogId, why }
        }
        const itemId = Number(record.item)
        if (Number.isInteger(itemId) && itemId > 0) {
          return { kind: 'base' as const, item: itemId, why }
        }
        return null
      })
      .filter((entry): entry is { kind: 'catalog', id: string, why: string } | { kind: 'base', item: number, why: string } => entry !== null)
      .slice(0, 4)

    return {
      phase: phase === 'recommend' && recs.length === 0 ? 'text' : phase,
      text: typeof parsed.text === 'string' ? parsed.text : '',
      questions: Array.isArray(parsed.questions) ? parsed.questions.filter(q => typeof q === 'string').slice(0, 2) : [],
      presets: Array.isArray(parsed.presets) ? parsed.presets.filter(p => typeof p === 'string').slice(0, 4) : [],
      recs,
      note: typeof parsed.note === 'string' ? parsed.note : ''
    }
  } catch (error) {
    const aborted = error instanceof Error && error.name === 'AbortError'
    return {
      phase: 'error',
      text: aborted ? 'Модель не ответила за 30 секунд. Попробуйте ещё раз.' : 'Модель недоступна. Проверьте ключ и баланс Ollama Cloud.'
    }
  } finally {
    clearTimeout(timer)
  }
})
