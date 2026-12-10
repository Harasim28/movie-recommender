<script setup lang="ts">
import { CATALOG } from '~/data/catalog'
import type { Match, Title } from '~/utils/recommender'

// Чат-консультант. Ответы приходят от /api/chat в виде «фаз»:
// ask (вопрос + быстрые кнопки), recommend (3 карточки), text, error.

interface ChatReply {
  phase: 'ask' | 'recommend' | 'text' | 'error'
  text: string
  questions?: string[]
  presets?: string[]
  recs?: ({ kind: 'catalog', id: string, why: string } | { kind: 'base', item: number, why: string })[]
  note?: string
}

type CardEntry
  = | { type: 'catalog', match: Match }
    | { type: 'base', itemId: number, why: string }

interface Bubble {
  role: 'user' | 'bot'
  text: string
  presets?: string[]
  cards?: CardEntry[]
  note?: string
  questions?: string[]
}

const HISTORY_LIMIT = 8

const byId = new Map<string, Title>(CATALOG.map(item => [item.id, item]))

function toMatch(rec: { id: string, why: string }): Match | null {
  const item = byId.get(rec.id)
  if (!item) return null
  // Процент — иллюстративный: чат не считает score, важна причина.
  // percent в чате не показывается (hideScore), поэтому любое значение; важна причина.
  // «Почему тебе» рисуем отдельной строкой, а не чипом: длинная фраза ломала карточку.
  return { item, percent: 0, reasons: [] }
}

const welcome: Bubble = {
  role: 'bot',
  text: 'Привет! Не знаете, что посмотреть? Расскажите, какое сейчас настроение и сколько есть времени — подберу три варианта.',
  presets: ['Хочу лёгкое и смешное', 'Хочу жёсткое и мрачное', 'Просто покажи что-нибудь']
}

const bubbles = ref<Bubble[]>([welcome])
const draft = ref('')
const pending = ref(false)
const sentHistory = ref<{ role: 'user' | 'assistant', content: string, recs?: string[] }[]>([])

const canSend = computed(() => !pending.value && draft.value.trim().length > 0)

async function send(message?: string) {
  const text = (message ?? draft.value).trim()
  if (!text || pending.value) return

  bubbles.value.push({ role: 'user', text })
  sentHistory.value.push({ role: 'user', content: text })
  draft.value = ''
  pending.value = true

  try {
    const reply = await $fetch<ChatReply>('/api/chat', {
      method: 'POST',
      body: {
        message: text,
        history: sentHistory.value.slice(-HISTORY_LIMIT),
        likedIds: []
      }
    })

    const cards: CardEntry[] = []
    for (const rec of reply.recs ?? []) {
      if (rec.kind === 'catalog') {
        const match = toMatch({ id: rec.id, why: rec.why })
        if (match) cards.push({ type: 'catalog', match })
      } else {
        cards.push({ type: 'base', itemId: rec.item, why: rec.why })
      }
    }

    bubbles.value.push({
      role: 'bot',
      text: reply.text || 'Не получилось сформулировать ответ, попробуйте иначе.',
      presets: reply.phase === 'ask' ? reply.presets : undefined,
      questions: reply.phase === 'ask' ? reply.questions : undefined,
      cards: cards.length > 0 ? cards : undefined,
      note: reply.note || undefined
    })
    sentHistory.value.push({
      role: 'assistant',
      content: reply.text || '',
      recs: (reply.recs ?? []).map(rec => (rec.kind === 'catalog' ? rec.id : `item:${rec.item}`))
    })
  } catch {
    bubbles.value.push({ role: 'bot', text: 'Сервер чата не отвечает. Проверьте, что бэкенд и ключ модели настроены, и попробуйте ещё раз.' })
  } finally {
    pending.value = false
  }
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    void send()
  }
}

function applyToPodbor(cards: CardEntry[]) {
  const ids = cards
    .filter((card): card is { type: 'catalog', match: Match } => card.type === 'catalog')
    .map(card => card.match.item.id)
  if (ids.length === 0) return
  void navigateTo(`/?liked=${encodeURIComponent(ids.join(','))}`)
}
</script>

<template>
  <div class="max-w-4xl mx-auto px-4 py-8 space-y-6">
    <SiteTabs />

    <header class="text-center space-y-2">
      <h1 class="text-3xl sm:text-4xl font-black tracking-tight">
        Чат с киноведущим
      </h1>
      <p class="text-muted">
        Не знаете, чего хотите? Расскажите о настроении — задам пару вопросов и предложу три варианта.
      </p>
    </header>

    <section class="space-y-4 pb-28">
      <div
        v-for="(bubble, index) in bubbles"
        :key="index"
        class="flex"
        :class="bubble.role === 'user' ? 'justify-end' : 'justify-start'"
      >
        <div
          class="max-w-[85%] rounded-2xl px-4 py-3 space-y-3"
          :class="bubble.role === 'user' ? 'bg-primary text-inverted' : 'bg-elevated border border-default'"
        >
          <p class="whitespace-pre-line">
            {{ bubble.text }}
          </p>

          <ul
            v-if="bubble.questions?.length"
            class="text-sm text-muted space-y-1"
          >
            <li
              v-for="question in bubble.questions"
              :key="question"
            >
              {{ question }}
            </li>
          </ul>

          <div
            v-if="bubble.presets?.length"
            class="flex flex-wrap gap-2"
          >
            <UButton
              v-for="preset in bubble.presets"
              :key="preset"
              size="sm"
              variant="soft"
              :disabled="pending"
              @click="send(preset)"
            >
              {{ preset }}
            </UButton>
          </div>

          <div
            v-if="bubble.cards?.length"
            class="space-y-3"
          >
            <div class="grid gap-4 sm:grid-cols-3">
              <template
                v-for="(entry, cardIndex) in bubble.cards"
                :key="cardIndex"
              >
                <div
                  v-if="entry.type === 'catalog'"
                  class="flex flex-col gap-2"
                >
                  <MovieCard
                    :match="entry.match"
                    hide-score
                  />
                  <p
                    v-if="entry.why"
                    class="rounded-lg bg-primary/10 p-2 text-xs text-primary"
                  >
                    {{ entry.why }}
                  </p>
                </div>
                <BaseMovieCard
                  v-else
                  :item-id="entry.itemId"
                  :why="entry.why"
                />
              </template>
            </div>
            <p
              v-if="bubble.note"
              class="text-sm text-muted"
            >
              {{ bubble.note }}
            </p>
            <UButton
              v-if="bubble.cards.some(card => card.type === 'catalog')"
              icon="i-lucide-sliders-horizontal"
              size="sm"
              variant="outline"
              @click="applyToPodbor(bubble.cards)"
            >
              Применить к подбору
            </UButton>
          </div>
        </div>
      </div>

      <div
        v-if="pending"
        class="flex items-center gap-2 text-muted text-sm"
      >
        <UIcon
          name="i-lucide-loader-circle"
          class="size-4 animate-spin"
        />
        печатает…
      </div>
    </section>

    <section class="sticky bottom-0 z-40 rounded-t-2xl border border-default bg-default p-3 shadow-[0_-8px_24px_rgba(0,0,0,0.45)]">
      <div class="flex items-end gap-2">
        <UTextarea
          v-model="draft"
          :rows="1"
          autoresize
          placeholder="Например: устал после пар, хочу лёгкое, есть полтора часа"
          :disabled="pending"
          class="flex-1"
          @keydown="onKeydown"
        />
        <UButton
          icon="i-lucide-send"
          :loading="pending"
          :disabled="!canSend"
          @click="send()"
        />
      </div>
    </section>
  </div>
</template>
