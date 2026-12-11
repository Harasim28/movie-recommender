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
  <article class="flex flex-col overflow-hidden rounded-xl border border-default bg-elevated">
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
        v-if="item.score"
        :label="`${Math.round(item.score * 100)}%`"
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
          @click="react('like')"
        />
        <UButton
          :icon="disliked ? 'i-lucide-thumbs-down' : 'i-lucide-thumbs-down'"
          :color="disliked ? 'warning' : 'neutral'"
          :variant="disliked ? 'solid' : 'ghost'"
          size="xs"
          :aria-label="`Не нравится: ${item.title}`"
          @click="react('dislike')"
        />
        <UButton
          :icon="isWatched ? 'i-lucide-check-check' : 'i-lucide-check'"
          :color="isWatched ? 'success' : 'neutral'"
          :variant="isWatched ? 'solid' : 'ghost'"
          size="xs"
          :aria-label="`Просмотрено: ${item.title}`"
          @click="markWatched"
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
          @click="openWatch"
        />
      </div>
    </div>
  </article>
</template>
