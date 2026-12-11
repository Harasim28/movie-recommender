<script setup lang="ts">
import type { Match } from '~/utils/recommender'
import { POSTERS } from '~/data/posters'
import { WATCH_SERVICES } from '~/data/watchlinks'

const props = defineProps<{ match: Match, hideScore?: boolean }>()

// детерминированный градиент по id
const hue = computed(() => {
  let h = 0
  for (const c of props.match.item.id) h = (h * 31 + c.charCodeAt(0)) % 360
  return h
})
const coverStyle = computed(() => ({
  background: `linear-gradient(135deg, hsl(${hue.value} 60% 22%), hsl(${(hue.value + 40) % 360} 55% 38%))`
}))
const initials = computed(() =>
  props.match.item.title
    .replace(/[«»]/g, '')
    .split(' ')
    .filter(w => /[а-яa-zё]/i.test(w[0] ?? ''))
    .slice(0, 2)
    .map(w => w[0]!.toUpperCase())
    .join('')
)
// реальный постер, если скачан на этапе сборки; градиент остаётся подложкой на случай ошибки загрузки
const poster = computed(() => POSTERS[props.match.item.id])
const posterFailed = ref(false)

// --- модалка «Подробнее» ---
const modalOpen = ref(false)
const links = computed(() => {
  const it = props.match.item
  return WATCH_SERVICES.map(s => ({
    id: s.id,
    name: s.name,
    hint: s.hint,
    href: s.build({ ru: it.title, en: it.enTitle, year: it.year })
  }))
})
const keywordText = computed(() => props.match.item.keywords.join(', '))

// --- оценки и метаданные (этап 2: /api/ratings и /api/meta) ---
interface ProviderRating { provider: string, label: string, score: number, votes?: number, url?: string }
interface MetaPart { title: string, year?: number | null, order?: number, tmdbId?: number, itemId?: string }
interface TitleMeta {
  kind?: 'movie' | 'series'
  runtimeMin?: number | null
  seasons?: number | null
  episodes?: number | null
  avgEpisodeMin?: number | null
  collection?: { name: string, parts: MetaPart[] } | null
}
const meta = ref<TitleMeta | null>(null)
const ratings = ref<{ ratings: ProviderRating[], average: { score: number, votes: number, providers: number } | null } | null>(null)
const detailsLoading = ref(false)

async function loadDetails() {
  if (meta.value || detailsLoading.value) return
  detailsLoading.value = true
  try {
    const id = props.match.item.id
    const [m, r] = await Promise.all([
      $fetch<TitleMeta>(`/api/meta/${encodeURIComponent(id)}`).catch(() => null),
      $fetch<{ ratings: ProviderRating[], average: { score: number, votes: number, providers: number } | null }>(`/api/ratings/${encodeURIComponent(id)}`).catch(() => null)
    ])
    meta.value = m
    ratings.value = r
  } finally {
    detailsLoading.value = false
  }
}

const { user } = useAuth()
const data = useUserData()
const toast = useToast()

// Сервер хранит канонический ml:<id>, а витринная карточка — cat-ключ.
// Без перевода лайк и «просмотрено» теряются после перезагрузки.
const itemKey = ref(props.match.item.id)
onMounted(async () => {
  const map = await $fetch<Record<string, string>>(`/api/item-map?ids=${encodeURIComponent(props.match.item.id)}`).catch(() => null)
  const canonical = map?.[props.match.item.id]
  if (canonical) itemKey.value = canonical
  if (user.value) await data.ensure()
})

watch(modalOpen, (open) => {
  if (open) {
    loadDetails()
    if (user.value) data.ensure()
  }
})

const isWatched = computed(() => data.watched(itemKey.value))
const liked = computed(() => data.signalOf(itemKey.value) === 'like')
const disliked = computed(() => data.signalOf(itemKey.value) === 'dislike')

function requireLogin(): boolean {
  if (user.value) return true
  toast.add({ title: 'Нужен вход', description: 'Войдите, чтобы сохранять фильмы и оценки.', color: 'warning' })
  return false
}

async function toggleWatched() {
  if (!requireLogin()) return
  await data.setWatched(itemKey.value, !isWatched.value)
}

async function react(signal: 'like' | 'dislike') {
  if (!requireLogin()) return
  await data.toggleSignal(itemKey.value, signal)
}

function openExternal() {
  if (user.value) data.setWatched(itemKey.value, true).catch(() => {})
}

const watchPart = (part: MetaPart) => `https://www.justwatch.com/ru/search?q=${encodeURIComponent(part.year ? `${part.title} (${part.year})` : part.title)}`
</script>

<template>
  <div
    class="border-default bg-default/60 ring-default hover:ring-primary/40 hover:-translate-y-1 hover:shadow-lg hover:shadow-black/20 rounded-xl ring transition-all duration-200 cursor-pointer select-none"
    role="button"
    tabindex="0"
    :aria-label="`Подробнее: ${match.item.title}`"
    @click="modalOpen = true"
    @keydown.enter.prevent="modalOpen = true"
    @keydown.space.prevent="modalOpen = true"
  >
    <div
      class="aspect-2/3 relative rounded-t-xl flex items-center justify-center overflow-hidden"
      :style="coverStyle"
    >
      <img
        v-if="poster && !posterFailed"
        :src="poster"
        :alt="match.item.title"
        loading="lazy"
        class="absolute inset-0 z-10 size-full object-cover"
        @error="posterFailed = true"
      >
      <span
        v-else
        class="text-5xl font-black text-white/80 tracking-widest drop-shadow"
      >{{ initials }}</span>
      <UBadge
        v-if="!hideScore"
        :label="`${match.percent}%`"
        color="primary"
        variant="solid"
        size="lg"
        class="absolute top-2 right-2 z-20 font-bold"
      />
    </div>
    <div class="p-4 space-y-2">
      <div class="flex items-baseline justify-between gap-2">
        <div class="font-semibold">
          {{ match.item.title }}
        </div>
        <span class="text-sm text-toned shrink-0 font-medium">★ {{ match.item.rating.toFixed(1) }}</span>
      </div>
      <div class="flex flex-wrap gap-1">
        <UBadge
          :label="match.item.type"
          color="neutral"
          variant="subtle"
          size="sm"
        />
        <UBadge
          :label="String(match.item.year)"
          color="neutral"
          variant="subtle"
          size="sm"
        />
        <UBadge
          v-for="g in match.item.genres.slice(0, 2)"
          :key="g"
          :label="g"
          color="neutral"
          variant="subtle"
          size="sm"
        />
      </div>
      <p class="text-sm text-muted line-clamp-2">
        {{ match.item.desc }}
      </p>
      <div class="flex items-center justify-between gap-2 pt-1">
        <div class="flex flex-wrap gap-1">
          <span
            v-for="r in match.reasons"
            :key="r.label"
            class="text-xs bg-primary/10 text-primary rounded-full px-2 py-0.5"
          >{{ r.label }}</span>
        </div>
        <span class="text-xs text-muted shrink-0 inline-flex items-center gap-1">
          Подробнее
          <UIcon
            name="i-lucide-arrow-up-right"
            class="size-3"
          />
        </span>
      </div>
    </div>
  </div>

  <UModal
    v-model:open="modalOpen"
    :title="match.item.title"
    :ui="{ content: 'max-h-[90vh] overflow-y-auto' }"
  >
    <template #body>
      <div class="space-y-4">
        <div class="flex gap-4">
          <div
            class="w-28 shrink-0 aspect-2/3 rounded-lg overflow-hidden relative flex items-center justify-center"
            :style="coverStyle"
          >
            <img
              v-if="poster && !posterFailed"
              :src="poster"
              :alt="match.item.title"
              loading="lazy"
              class="absolute inset-0 z-10 size-full object-cover"
              @error="posterFailed = true"
            >
            <span
              v-else
              class="text-3xl font-black text-white/80 tracking-widest drop-shadow"
            >{{ initials }}</span>
          </div>
          <div class="space-y-2 min-w-0">
            <h3 class="text-lg font-bold">
              {{ match.item.title }} <span class="text-muted font-normal text-base">({{ match.item.year }})</span>
              <span
                v-if="match.item.enTitle"
                class="block text-sm text-muted font-normal"
              >{{ match.item.enTitle }}</span>
            </h3>
            <p class="text-sm">
              {{ match.item.type }} · ★ {{ match.item.rating.toFixed(1) }}<template v-if="!hideScore">
                · совпадение {{ match.percent }}%
              </template>
            </p>
            <p class="text-sm text-muted">
              {{ match.item.desc }}
            </p>
          </div>
        </div>

        <div class="flex flex-wrap gap-1">
          <UBadge
            v-for="g in match.item.genres"
            :key="g"
            :label="g"
            color="neutral"
            variant="subtle"
            size="sm"
          />
          <UBadge
            v-for="m in match.item.moods"
            :key="m"
            :label="m"
            color="neutral"
            variant="outline"
            size="sm"
          />
        </div>
        <p class="text-xs text-muted">
          Ключевые слова: {{ keywordText }}
        </p>

        <div
          v-if="detailsLoading"
          class="flex items-center gap-2 text-sm text-muted"
        >
          <UIcon
            name="i-lucide-loader-circle"
            class="size-4 animate-spin"
          />
          Загружаем оценки и метаданные…
        </div>

        <template v-else>
          <div
            v-if="meta"
            class="space-y-2"
          >
            <div class="flex flex-wrap gap-1">
              <UBadge
                v-if="meta.kind === 'movie' && meta.runtimeMin"
                :label="`${meta.runtimeMin} мин`"
                color="neutral"
                variant="subtle"
                size="sm"
              />
              <UBadge
                v-if="meta.kind === 'series' && meta.seasons"
                :label="`${meta.seasons} сез.`"
                color="neutral"
                variant="subtle"
                size="sm"
              />
              <UBadge
                v-if="meta.kind === 'series' && meta.episodes"
                :label="`${meta.episodes} сер.`"
                color="neutral"
                variant="subtle"
                size="sm"
              />
              <UBadge
                v-if="meta.kind === 'series' && meta.avgEpisodeMin"
                :label="`~${Math.round(meta.avgEpisodeMin)} мин/серия`"
                color="neutral"
                variant="subtle"
                size="sm"
              />
              <UBadge
                v-if="meta.collection && meta.collection.parts.length"
                :label="`${meta.collection.parts.length} частей`"
                color="neutral"
                variant="subtle"
                size="sm"
              />
            </div>

            <div
              v-if="meta.collection && meta.collection.parts.length"
              class="rounded-lg border border-default p-2"
            >
              <p class="mb-1 text-xs font-semibold">
                Порядок просмотра: {{ meta.collection.name }}
              </p>
              <ol class="space-y-1">
                <li
                  v-for="(part, index) in [...meta.collection.parts].sort((a, b) => (a.order ?? 0) - (b.order ?? 0))"
                  :key="`${part.tmdbId}-${index}`"
                  class="flex items-center gap-2 text-xs"
                >
                  <span class="w-4 text-muted">{{ index + 1 }}.</span>
                  <a
                    :href="watchPart(part)"
                    target="_blank"
                    rel="noopener nofollow"
                    class="truncate text-primary hover:underline"
                  >{{ part.title }}<span class="text-muted"> ({{ part.year }})</span></a>
                  <UButton
                    v-if="user"
                    icon="i-lucide-check"
                    size="xs"
                    color="neutral"
                    variant="ghost"
                    :aria-label="`Просмотрено: ${part.title}`"
                    @click="data.setWatched(itemKey, true)"
                  />
                </li>
              </ol>
            </div>
          </div>

          <div
            v-if="ratings && ratings.ratings.length"
            class="rounded-lg border border-default p-2"
          >
            <div class="flex flex-wrap items-center gap-2">
              <UBadge
                v-if="ratings.average"
                :label="`средняя ${ratings.average.score.toFixed(1)}`"
                color="primary"
                variant="solid"
                size="sm"
              />
              <a
                v-for="r in ratings.ratings"
                :key="r.provider"
                :href="r.url || '#'"
                target="_blank"
                rel="noopener nofollow"
                class="text-xs text-muted hover:text-primary"
              >{{ r.label }} {{ r.score.toFixed(1) }}<template v-if="r.votes">
                ({{ r.votes }})
              </template></a>
            </div>
          </div>
        </template>

        <div class="flex flex-wrap gap-2">
          <UButton
            :icon="liked ? 'i-lucide-heart' : 'i-lucide-heart'"
            :label="liked ? 'В избранном' : 'Нравится'"
            :color="liked ? 'error' : 'neutral'"
            :variant="liked ? 'solid' : 'soft'"
            size="sm"
            @click="react('like')"
          />
          <UButton
            :icon="disliked ? 'i-lucide-thumbs-down' : 'i-lucide-thumbs-down'"
            :label="disliked ? 'Скрыть похожее' : 'Не моё'"
            :color="disliked ? 'warning' : 'neutral'"
            :variant="disliked ? 'solid' : 'soft'"
            size="sm"
            @click="react('dislike')"
          />
          <UButton
            :icon="isWatched ? 'i-lucide-check-check' : 'i-lucide-check'"
            :label="isWatched ? 'Просмотрено' : 'Отметить просмотренным'"
            :color="isWatched ? 'success' : 'neutral'"
            variant="soft"
            size="sm"
            @click="toggleWatched"
          />
        </div>

        <USeparator label="Где смотреть" />

        <div class="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <UButton
            v-for="l in links"
            :key="l.id"
            :label="l.name"
            :title="l.hint ?? l.name"
            :to="l.href"
            target="_blank"
            rel="noopener nofollow"
            color="neutral"
            variant="outline"
            size="sm"
            block
            icon="i-lucide-external-link"
            @click="openExternal"
          />
        </div>
        <p class="text-xs text-muted">
          Ссылки открывают поиск по сервису — наличие тайтла проверяется на месте.
        </p>
      </div>
    </template>
  </UModal>
</template>
