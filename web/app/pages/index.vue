<script setup lang="ts">
import { MOODS, GENRES, CATALOG } from '~/data/catalog'
import type { Prefs } from '~/utils/recommender'
import type { MlItem } from '~/utils/ml'

const STORAGE_KEY = 'kinovektor-prefs-v1'
const route = useRoute()

const DEFAULT_PREFS: Prefs = {
  genres: ['фантастика', 'триллер'],
  moods: ['умное'],
  keywords: [],
  minRating: 7,
  eraBias: 40,
  likedIds: [],
  customMood: ''
}

const PAGE_SIZE = 9

const prefs = reactive<Prefs>({ ...DEFAULT_PREFS })

const likedOptions = CATALOG.map(t => ({ label: `${t.title} (${t.type}, ${t.year})`, value: t.id }))

const likedProxy = computed({
  get: () => likedOptions.filter(o => prefs.likedIds.includes(o.value)),
  set: (v: { label: string, value: string }[]) => { prefs.likedIds = v.map(o => o.value) }
})

const items = ref<MlItem[]>([])
const submitted = ref(false)
const visibleCount = ref(PAGE_SIZE)
const loading = ref(false)
const recReason = ref('')
const recRelaxed = ref<string | null>(null)

// Подбор идёт по полному каталогу MovieLens (9742), а не по витрине 78.
// likedIds витрины сервер сам превращает в MovieLens id, остальные сигналы
// (история, библиотека, дизлайки) берёт из сессии.
async function loadRecs(limit = PAGE_SIZE) {
  loading.value = true
  try {
    const data = await $fetch<{ items: MlItem[], source: string }>('/api/recs', {
      method: 'POST',
      body: {
        likedIds: prefs.likedIds,
        limit,
        prefs: {
          genres: prefs.genres,
          moods: prefs.moods,
          keywords: prefs.keywords,
          customMood: prefs.customMood,
          minRating: prefs.minRating,
          eraBias: prefs.eraBias
        }
      }
    })
    items.value = data.items || []
    recReason.value = data.source
    recRelaxed.value = (data as { relaxed?: string | null }).relaxed ?? null
  } catch {
    recReason.value = 'error'
  } finally {
    loading.value = false
  }
}

const results = computed(() => items.value.slice(0, visibleCount.value))
const hasMore = computed(() => items.value.length >= visibleCount.value)

// --- сортировки ---
type ChipSort = 'popular' | 'alpha'
type ResultSort = 'match' | 'rating' | 'newest'
const genreSort = ref<ChipSort>('popular')
const keywordSort = ref<ChipSort>('popular')
const resultSort = ref<ResultSort>('match')

// популярность = сколько тайтлов каталога несут тег
const genreCounts = computed<Record<string, number>>(() => {
  const c: Record<string, number> = {}
  for (const t of CATALOG) for (const g of t.genres) c[g] = (c[g] ?? 0) + 1
  return c
})
const keywordCounts = computed<Record<string, number>>(() => {
  const c: Record<string, number> = {}
  for (const t of CATALOG) for (const k of t.keywords) c[k] = (c[k] ?? 0) + 1
  return c
})

function sortChips(tags: string[], counts: Record<string, number>, mode: ChipSort) {
  return [...tags].sort((a, b) => (mode === 'popular'
    ? (counts[b] ?? 0) - (counts[a] ?? 0) || a.localeCompare(b, 'ru')
    : a.localeCompare(b, 'ru')))
}
const sortedGenres = computed(() => sortChips([...GENRES], genreCounts.value, genreSort.value))
// ключевая строка сортировки тегов (подсказки и выбранные теги следуют ей)
const sortedKeywords = computed(() => sortChips(Object.keys(keywordCounts.value), keywordCounts.value, keywordSort.value))

// сортировка видимых результатов без пересчёта скоров
const sortedResults = computed(() => {
  const arr = [...results.value]
  if (resultSort.value === 'rating') arr.sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0))
  else if (resultSort.value === 'newest') arr.sort((a, b) => (b.year ?? 0) - (a.year ?? 0))
  else arr.sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
  return arr
})

// --- ключевые слова: multi-select + свободный ввод ---
const keywordInput = ref('')
const ALL_KEYWORDS = computed(() =>
  Object.keys(keywordCounts.value).sort((a, b) => a.localeCompare(b, 'ru'))
)
const keywordSuggestions = computed(() => {
  const q = keywordInput.value.trim().toLowerCase()
  const pool = q
    ? ALL_KEYWORDS.value.filter(k => !prefs.keywords.includes(k)
      && k.toLowerCase().includes(q))
    : sortedKeywords.value.slice(0, 14)
  return pool.slice(0, q ? 8 : 14)
})
function addKeyword(raw: string) {
  const k = raw.trim()
  if (!k) return
  const token = ALL_KEYWORDS.value.find(x => x.toLowerCase() === k.toLowerCase()) ?? k
  if (!prefs.keywords.includes(token)) prefs.keywords.push(token)
  keywordInput.value = ''
}
function removeKeyword(k: string) {
  prefs.keywords = prefs.keywords.filter(x => x !== k)
}

function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      v: 1,
      prefs: { ...prefs },
      submitted: submitted.value
    }))
  } catch { /* localStorage недоступен */ }
}

onMounted(() => {
  // Переход из чата: /?liked=matrix,inception — лайки подставляем до чтения localStorage.
  const likedParam = route.query.liked
  const requested = typeof likedParam === 'string' ? likedParam.split(',').map(id => id.trim()).filter(Boolean) : []
  const valid = requested.filter(id => CATALOG.some(title => title.id === id))
  if (valid.length > 0) {
    prefs.likedIds = valid
    visibleCount.value = PAGE_SIZE
    submitted.value = true
    void loadRecs()
    persist()
    return
  }

  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) {
      const saved = JSON.parse(raw) as { prefs?: Partial<Prefs>, submitted?: boolean }
      if (saved.prefs) {
        if (Array.isArray(saved.prefs.genres)) prefs.genres = saved.prefs.genres
        if (Array.isArray(saved.prefs.moods)) prefs.moods = saved.prefs.moods
        if (Array.isArray(saved.prefs.keywords)) prefs.keywords = saved.prefs.keywords
        if (Array.isArray(saved.prefs.likedIds)) prefs.likedIds = saved.prefs.likedIds
        if (typeof saved.prefs.minRating === 'number') prefs.minRating = saved.prefs.minRating
        if (typeof saved.prefs.eraBias === 'number') prefs.eraBias = saved.prefs.eraBias
        if (typeof saved.prefs.customMood === 'string') prefs.customMood = saved.prefs.customMood
      }
      submitted.value = saved.submitted ?? true
    }
  } catch { /* localStorage недоступен */ }
  void loadRecs()
  persist()
})

watch(prefs, persist, { deep: true })
watch(submitted, persist)

// Фильтры должны влиять сразу: перезапрашиваем выдачу после паузы,
// чтобы быстрые клики по чипам не порождали запрос на каждый клик.
let recsTimer: ReturnType<typeof setTimeout> | undefined
watch(prefs, () => {
  if (!submitted.value && !items.value.length) return
  clearTimeout(recsTimer)
  recsTimer = setTimeout(() => void loadRecs(), 500)
}, { deep: true })
onBeforeUnmount(() => clearTimeout(recsTimer))

function onSubmit() {
  visibleCount.value = PAGE_SIZE
  submitted.value = true
  void loadRecs()
  persist()
}

function onShowMore() {
  visibleCount.value += PAGE_SIZE
  void loadRecs(visibleCount.value)
}

function onReset() {
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch { /* localStorage недоступен */ }
  Object.assign(prefs, { ...DEFAULT_PREFS, keywords: [] })
  visibleCount.value = PAGE_SIZE
  submitted.value = false
  void loadRecs()
}
</script>

<template>
  <div>
    <div class="pt-6">
      <SiteTabs />
    </div>

    <!-- HERO -->
    <section class="relative overflow-hidden">
      <div class="absolute inset-0 -z-10 bg-[radial-gradient(80%_60%_at_50%_0%,color-mix(in_oklch,var(--ui-primary)_22%,transparent),transparent)]" />
      <div class="max-w-4xl mx-auto px-4 pt-16 pb-12 text-center space-y-4">
        <h1 class="text-4xl sm:text-5xl font-black tracking-tight">
          Что посмотреть сегодня?
        </h1>
        <p class="text-lg text-muted max-w-2xl mx-auto">
          Отметьте любимые жанры и настроение — «КиноВектор» подберёт фильм по вашему профилю:
          истории просмотра, библиотеке и оценкам. Войдите, чтобы профиль сохранялся на сервере.
        </p>
        <div class="flex justify-center gap-2">
          <UButton
            icon="i-lucide-sparkles"
            size="lg"
            to="#prefs"
          >
            Настроить подбор
          </UButton>
        </div>
      </div>
    </section>

    <!-- PREFERENCES -->
    <section
      id="prefs"
      class="max-w-5xl mx-auto px-4 py-8"
    >
      <UCard variant="subtle">
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon
              name="i-lucide-sliders-horizontal"
              class="size-5 text-primary"
            />
            <h2 class="text-xl font-bold">
              Ваши предпочтения
            </h2>
          </div>
        </template>

        <div class="space-y-8">
          <!-- жанры -->
          <div>
            <div class="flex items-center justify-between mb-3">
              <h3 class="font-semibold">
                Жанры
              </h3>
              <USelect
                v-model="genreSort"
                :items="[
                  { label: 'по популярности', value: 'popular' },
                  { label: 'по алфавиту', value: 'alpha' }
                ]"
                size="sm"
                class="w-44"
              />
            </div>
            <div class="flex flex-wrap gap-2">
              <UChip
                v-for="g in sortedGenres"
                :key="g"
                inset
                :text="String(genreCounts[g] ?? 0)"
                color="neutral"
              >
                <UButton
                  :label="`${g} (${genreCounts[g] ?? 0})`"
                  size="sm"
                  :color="prefs.genres.includes(g) ? 'primary' : 'neutral'"
                  :variant="prefs.genres.includes(g) ? 'solid' : 'outline'"
                  @click="prefs.genres.includes(g) ? prefs.genres = prefs.genres.filter(x => x !== g) : prefs.genres.push(g)"
                />
              </UChip>
            </div>
          </div>

          <!-- настроение -->
          <div>
            <h3 class="font-semibold mb-3">
              Настроение
            </h3>
            <div class="flex flex-wrap gap-2">
              <UButton
                v-for="m in MOODS"
                :key="m"
                :label="m"
                size="sm"
                :color="prefs.moods.includes(m) ? 'primary' : 'neutral'"
                :variant="prefs.moods.includes(m) ? 'solid' : 'outline'"
                @click="prefs.moods.includes(m) ? prefs.moods = prefs.moods.filter(x => x !== m) : prefs.moods.push(m)"
              />
            </div>
            <UInput
              v-model="prefs.customMood"
              placeholder="Своё настроение…"
              icon="i-lucide-plus"
              class="mt-3 max-w-xs"
            />
          </div>

          <!-- ключевые слова -->
          <div>
            <div class="flex items-center justify-between mb-3">
              <h3 class="font-semibold">
                Ключевые слова
              </h3>
              <USelect
                v-model="keywordSort"
                :items="[
                  { label: 'по популярности', value: 'popular' },
                  { label: 'по алфавиту', value: 'alpha' }
                ]"
                size="sm"
                class="w-44"
              />
            </div>
            <UInput
              v-model="keywordInput"
              placeholder="Например: киберпанк, нуар, космос…"
              icon="i-lucide-tag"
              class="max-w-md"
              @keydown.enter.prevent="addKeyword(keywordInput)"
            />
            <div class="mt-2 flex flex-wrap gap-1 max-w-2xl">
              <UButton
                v-for="s in keywordSuggestions"
                :key="s"
                :label="`${s} (${keywordCounts[s] ?? 0})`"
                size="xs"
                color="neutral"
                variant="soft"
                :icon="prefs.keywords.includes(s) ? 'i-lucide-check' : 'i-lucide-plus'"
                @click="prefs.keywords.includes(s) ? removeKeyword(s) : addKeyword(s)"
              />
            </div>
            <div
              v-if="prefs.keywords.length"
              class="mt-2 flex flex-wrap gap-1"
            >
              <span
                v-for="k in prefs.keywords"
                :key="k"
                class="inline-flex items-center gap-1 text-xs bg-primary/10 text-primary rounded-full pl-2 pr-1 py-1"
              >
                {{ k }}
                <button
                  type="button"
                  class="rounded-full hover:bg-primary/20 p-0.5"
                  :aria-label="`Убрать тег ${k}`"
                  @click="removeKeyword(k)"
                >
                  <UIcon
                    name="i-lucide-x"
                    class="size-3"
                  />
                </button>
              </span>
            </div>
            <p class="mt-2 text-xs text-muted">
              Печатайте и жмите Enter — работает и свободный ввод. Чипсы: тег (N тайтлов).
            </p>
          </div>

          <!-- слайдеры -->
          <div class="grid sm:grid-cols-2 gap-8">
            <div>
              <h3 class="font-semibold mb-2 flex justify-between">
                <span>Минимальный рейтинг</span><span class="text-primary">{{ prefs.minRating }}</span>
              </h3>
              <USlider
                v-model="prefs.minRating"
                :min="1"
                :max="9"
                :step="1"
              />
            </div>
            <div>
              <h3 class="font-semibold mb-2 flex justify-between">
                <span>Свежесть</span>
                <span class="text-primary text-sm">
                  {{ prefs.eraBias < -30 ? 'классика' : prefs.eraBias > 30 ? 'новинки' : 'любая эра' }}
                </span>
              </h3>
              <USlider
                v-model="prefs.eraBias"
                :min="-100"
                :max="100"
                :step="10"
              />
              <div class="flex justify-between text-xs text-muted mt-1">
                <span>старое кино</span><span>новинки</span>
              </div>
            </div>
          </div>

          <!-- любимые -->
          <div>
            <h3 class="font-semibold mb-3">
              Что вам уже нравится? <span class="text-muted text-sm font-normal">(необязательно)</span>
            </h3>
            <UInputMenu
              v-model="likedProxy"
              :items="likedOptions"
              multiple
              searchable
              placeholder="Начните печатать название…"
              class="max-w-md"
            />
          </div>

          <div class="flex gap-3">
            <UButton
              label="Показать подборку"
              icon="i-lucide-sparkles"
              size="lg"
              class="flex-1 justify-center"
              @click="onSubmit"
            />
            <UButton
              label="Сбросить"
              icon="i-lucide-rotate-ccw"
              color="neutral"
              variant="outline"
              size="lg"
              @click="onReset"
            />
          </div>
        </div>
      </UCard>
    </section>

    <!-- RESULTS -->
    <section class="max-w-6xl mx-auto px-4 pb-20">
      <div class="flex items-end justify-between mb-6">
        <div class="flex items-center gap-2">
          <UIcon
            name="i-lucide-trophy"
            class="size-5 text-primary"
          />
          <h2 class="text-2xl font-bold">
            Рекомендации
          </h2>
        </div>
        <div class="flex items-center gap-3">
          <USelect
            v-model="resultSort"
            :items="[
              { label: 'по совпадению', value: 'match' },
              { label: 'по рейтингу', value: 'rating' },
              { label: 'по новизне', value: 'newest' }
            ]"
            size="sm"
            class="w-44"
          />
          <UBadge
            :label="recReason === 'error' ? 'нет связи с бэкендом' : recReason === 'backend' ? 'полный каталог' : 'популярное'"
            color="neutral"
            variant="subtle"
          />
          <UBadge
            v-if="recRelaxed"
            :label="recRelaxed === 'rating' ? 'фильтр рейтинга ослаблен' : 'фильтры ослаблены'"
            color="warning"
            variant="subtle"
          />
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <MlMovieCard
          v-for="m in sortedResults"
          :key="m.itemId"
          :item="m"
        />
      </div>

      <UButton
        v-if="hasMore && !loading"
        label="Показать ещё"
        icon="i-lucide-chevron-down"
        color="neutral"
        variant="outline"
        size="lg"
        class="mt-6"
        block
        @click="onShowMore"
      />
      <div
        v-if="loading"
        class="mt-6 grid place-items-center py-6"
      >
        <UIcon
          name="i-lucide-loader-circle"
          class="size-6 animate-spin text-primary"
        />
      </div>
      <p
        v-if="!loading && !sortedResults.length"
        class="mt-6 rounded-xl border border-default p-10 text-center text-muted"
      >
        Ничего не нашлось — попробуйте изменить фильтры или войти, чтобы подбор учитывал историю.
      </p>
    </section>
  </div>
</template>
