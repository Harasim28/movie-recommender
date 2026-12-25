<script setup lang="ts">
import type { MlItem } from '~/utils/ml'
import { mlWatchUrl, genreList } from '~/utils/ml'

const props = defineProps<{ item: MlItem, why?: string }>()

const { user } = useAuth()
const data = useUserData()
const toast = useToast()

onMounted(async () => {
  if (user.value) await data.ensure()
})

const posterFailed = ref(false)
const modalPosterFailed = ref(false)
const detailsOpen = ref(false)
interface ProviderRating { provider: string, label: string, score: number, votes?: number, url?: string }
interface MetaPart { title: string, year?: number | null, order?: number, tmdbId?: number }
interface TitleMeta {
  kind?: 'movie' | 'series'
  overview?: string
  runtimeMin?: number | null
  seasons?: number | null
  episodes?: number | null
  avgEpisodeMin?: number | null
  collection?: { name: string, parts: MetaPart[] } | null
}
const meta = ref<TitleMeta | null>(null)
const ratings = ref<{ ratings: ProviderRating[], average: { score: number, votes: number } | null } | null>(null)
const detailsLoading = ref(false)

async function loadDetails() {
  if (meta.value || detailsLoading.value) return
  detailsLoading.value = true
  try {
    const [m, r] = await Promise.all([
      $fetch<TitleMeta>(`/api/meta/${encodeURIComponent(props.item.itemId)}`).catch(() => null),
      $fetch<{ ratings: ProviderRating[], average: { score: number, votes: number } | null }>(`/api/ratings/${encodeURIComponent(props.item.itemId)}`).catch(() => null)
    ])
    meta.value = m
    ratings.value = r
  } finally {
    detailsLoading.value = false
  }
}

async function openDetails() {
  detailsOpen.value = true
  modalPosterFailed.value = false
  if (user.value) await data.ensure()
  await loadDetails()
}

const watchPart = (part: MetaPart) => `https://www.justwatch.com/ru/search?q=${encodeURIComponent(part.year ? `${part.title} (${part.year})` : part.title)}`
const percent = computed(() => (props.item.score != null && props.item.score <= 1 ? Math.round(props.item.score * 100) : null))
const genres = computed(() => genreList(props.item.genres))
const poster = computed(() => props.item.posterUrl || `/api/ml-poster/${props.item.movieLensId}`)
const watchHref = computed(() => props.item.watchUrl || mlWatchUrl(props.item.title, props.item.year))
const liked = computed(() => data.signalOf(props.item.itemId) === 'like')
const disliked = computed(() => data.signalOf(props.item.itemId) === 'dislike')
const isWatched = computed(() => data.watched(props.item.itemId))
const initials = computed(() => props.item.title.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]?.toUpperCase()).join(''))

function requireLogin(): boolean {
  if (user.value) return true
  toast.add({ title: 'Нужен вход', description: 'Войдите, чтобы сохранять фильмы и оценки.', color: 'warning' })
  return false
}

async function markWatched() {
  if (!requireLogin()) return
  await data.setWatched(props.item.itemId, !isWatched.value)
}

async function react(signal: 'like' | 'dislike') {
  if (!requireLogin()) return
  await data.toggleSignal(props.item.itemId, signal)
}

function openWatch() {
  if (user.value) data.setWatched(props.item.itemId, true).catch(() => {})
}
</script>

<template>
  <article
    role="button"
    tabindex="0"
    class="flex cursor-pointer flex-col overflow-hidden rounded-xl border border-default bg-elevated transition hover:border-primary/60"
    @click="openDetails"
    @keydown.enter="openDetails"
    @keydown.space.prevent="openDetails"
  >
    <div class="relative aspect-2/3 overflow-hidden bg-neutral-800">
      <img
        v-if="!posterFailed"
        :src="poster"
        :alt="item.title"
        loading="lazy"
        class="absolute inset-0 size-full object-cover"
        @error="posterFailed = true"
      >
      <div
        v-else
        class="absolute inset-0 grid place-items-center text-4xl font-black text-white/70"
      >
        {{ initials }}
      </div>
      <UBadge
        v-if="percent != null"
        :label="`${percent}%`"
        color="primary"
        variant="solid"
        size="sm"
        class="absolute left-2 top-2 font-bold"
      />
      <UBadge
        v-if="isWatched"
        label="просмотрено"
        icon="i-lucide-check"
        color="success"
        variant="solid"
        size="sm"
        class="absolute right-2 top-2"
      />
    </div>

    <div class="flex flex-1 flex-col gap-2 p-3">
      <h3 class="text-base font-bold leading-tight">
        {{ item.title }}
      </h3>
      <p class="text-xs text-muted">
        {{ [item.year, item.rating ? `★ ${item.rating.toFixed(1)}` : null].filter(Boolean).join(' · ') }}
      </p>
      <div class="flex flex-wrap gap-1">
        <span
          v-for="genre in genres.slice(0, 3)"
          :key="genre"
          class="rounded-full bg-default px-2 py-0.5 text-[11px] text-muted"
        >{{ genre }}</span>
      </div>

      <p
        v-if="why"
        class="rounded-lg bg-primary/10 p-2 text-xs text-primary"
      >
        {{ why }}
      </p>

      <div class="mt-auto flex items-center gap-1 pt-1">
        <UButton
          :icon="liked ? 'i-lucide-heart' : 'i-lucide-heart'"
          :color="liked ? 'error' : 'neutral'"
          :variant="liked ? 'solid' : 'ghost'"
          size="xs"
          :aria-label="`Нравится: ${item.title}`"
          @click.stop="react('like')"
        />
        <UButton
          :icon="disliked ? 'i-lucide-thumbs-down' : 'i-lucide-thumbs-down'"
          :color="disliked ? 'warning' : 'neutral'"
          :variant="disliked ? 'solid' : 'ghost'"
          size="xs"
          :aria-label="`Не нравится: ${item.title}`"
          @click.stop="react('dislike')"
        />
        <UButton
          :icon="isWatched ? 'i-lucide-check-check' : 'i-lucide-check'"
          :color="isWatched ? 'success' : 'neutral'"
          :variant="isWatched ? 'solid' : 'ghost'"
          size="xs"
          :aria-label="`Просмотрено: ${item.title}`"
          @click.stop="markWatched"
        />
        <UButton
          icon="i-lucide-info"
          color="neutral"
          variant="ghost"
          size="xs"
          :aria-label="`Подробнее: ${item.title}`"
          @click.stop="openDetails"
        />
        <UButton
          :to="watchHref"
          target="_blank"
          rel="noopener nofollow"
          icon="i-lucide-external-link"
          label="Смотреть"
          color="neutral"
          variant="soft"
          size="xs"
          class="ml-auto"
          @click.stop="openWatch"
        />
      </div>
    </div>
  </article>

  <UModal
    v-model:open="detailsOpen"
    :ui="{ content: 'max-w-3xl' }"
  >
    <template #content>
      <div class="max-h-[85vh] overflow-y-auto">
        <div class="flex flex-col gap-4 p-5 sm:flex-row">
          <div class="relative mx-auto aspect-2/3 w-40 shrink-0 overflow-hidden rounded-lg bg-neutral-800 sm:mx-0">
            <img
              v-if="!modalPosterFailed"
              :src="poster"
              :alt="item.title"
              class="absolute inset-0 size-full object-cover"
              @error="modalPosterFailed = true"
            >
            <div
              v-else
              class="absolute inset-0 grid place-items-center text-4xl font-black text-white/70"
            >
              {{ initials }}
            </div>
            <UBadge
              v-if="percent != null"
              :label="`${percent}%`"
              color="primary"
              variant="solid"
              size="sm"
              class="absolute left-2 top-2 font-bold"
            />
          </div>

          <div class="min-w-0 flex-1 space-y-3">
            <div>
              <h2 class="text-xl font-bold leading-tight">
                {{ item.title }}
              </h2>
              <p class="text-sm text-muted">
                {{ [item.year, item.rating ? `★ ${item.rating.toFixed(1)}` : null].filter(Boolean).join(' · ') }}
              </p>
            </div>

            <div
              v-if="genres.length"
              class="flex flex-wrap gap-1"
            >
              <span
                v-for="genre in genres"
                :key="genre"
                class="rounded-full bg-default px-2 py-0.5 text-[11px] text-muted"
              >{{ genre }}</span>
            </div>

            <div
              v-if="meta"
              class="flex flex-wrap gap-1"
            >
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
            </div>

            <div
              v-if="detailsLoading"
              class="flex items-center gap-2 text-sm text-muted"
            >
              <UIcon
                name="i-lucide-loader-circle"
                class="size-4 animate-spin"
              />
              Загружаем описание и оценки…
            </div>

            <template v-else>
              <p
                v-if="meta?.overview"
                class="text-sm leading-relaxed text-default"
              >
                {{ meta.overview }}
              </p>
              <p
                v-else
                class="text-sm text-muted"
              >
                Описание для этого фильма пока недоступно.
              </p>

              <div class="flex flex-wrap items-center gap-2 pt-1">
                <UButton
                  :to="watchHref"
                  target="_blank"
                  rel="noopener nofollow"
                  icon="i-lucide-external-link"
                  label="Смотреть"
                  color="primary"
                  size="sm"
                  @click="openWatch"
                />
                <UButton
                  icon="i-lucide-heart"
                  :color="liked ? 'error' : 'neutral'"
                  :variant="liked ? 'solid' : 'soft'"
                  size="sm"
                  :aria-label="`Нравится: ${item.title}`"
                  @click="react('like')"
                />
                <UButton
                  icon="i-lucide-thumbs-down"
                  :color="disliked ? 'warning' : 'neutral'"
                  :variant="disliked ? 'solid' : 'soft'"
                  size="sm"
                  :aria-label="`Не нравится: ${item.title}`"
                  @click="react('dislike')"
                />
                <UButton
                  :icon="isWatched ? 'i-lucide-check-check' : 'i-lucide-check'"
                  :label="isWatched ? 'просмотрено' : 'отметить'"
                  :color="isWatched ? 'success' : 'neutral'"
                  :variant="isWatched ? 'solid' : 'soft'"
                  size="sm"
                  @click="markWatched"
                />
              </div>
            </template>
          </div>
        </div>

        <div
          v-if="!detailsLoading"
          class="space-y-4 px-5 pb-5"
        >
          <div
            v-if="meta?.collection && meta.collection.parts.length"
            class="rounded-lg border border-default p-3"
          >
            <p class="mb-1 text-xs font-semibold">
              Порядок просмотра: {{ meta.collection.name }}
            </p>
            <ol class="space-y-1">
              <li
                v-for="(part, index) in [...meta.collection.parts].sort((a, b) => (a.order ?? 0) - (b.order ?? 0))"
                :key="`${part.tmdbId}-${index}`"
                class="flex items-center gap-2 text-sm"
              >
                <span class="w-4 text-muted">{{ index + 1 }}.</span>
                <a
                  :href="watchPart(part)"
                  target="_blank"
                  rel="noopener nofollow"
                  class="truncate text-primary hover:underline"
                >{{ part.title }}<span class="text-muted"> ({{ part.year }})</span></a>
              </li>
            </ol>
          </div>

          <div
            v-if="ratings?.ratings.length"
            class="rounded-lg border border-default p-3"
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
          <p
            v-else
            class="text-xs text-muted"
          >
            Оценки для этой карточки пока недоступны.
          </p>
        </div>
      </div>
    </template>
  </UModal>
</template>
