<script setup lang="ts">
import type { MlItem } from '~/utils/ml'
import { mlWatchUrl, genreList } from '~/utils/ml'

interface SurpriseResponse {
  item: MlItem | null
  reason: 'profile' | 'popular' | string
}

const { user } = useAuth()
const data = useUserData()
const toast = useToast()

const item = ref<MlItem | null>(null)
const reason = ref('')
const pending = ref(false)
const posterFailed = ref(false)

async function roll() {
  pending.value = true
  posterFailed.value = false
  try {
    const response = await $fetch<SurpriseResponse>('/api/surprise', { method: 'POST' })
    item.value = response.item
    reason.value = response.reason
  } catch {
    toast.add({ title: 'Не получилось подобрать', color: 'error' })
  } finally {
    pending.value = false
  }
}

onMounted(async () => {
  if (user.value) await data.ensure()
  await roll()
})

watch(item, () => {
  posterFailed.value = false
})

const genres = computed(() => genreList(item.value?.genres))
const poster = computed(() => item.value ? (item.value.posterUrl || `/api/ml-poster/${item.value.movieLensId}`) : '')
const watchHref = computed(() => item.value ? (item.value.watchUrl || mlWatchUrl(item.value.title, item.value.year)) : '#')
const liked = computed(() => item.value ? data.signalOf(item.value.itemId) === 'like' : false)
const disliked = computed(() => item.value ? data.signalOf(item.value.itemId) === 'dislike' : false)
const isWatched = computed(() => item.value ? data.watched(item.value.itemId) : false)

function requireLogin(): boolean {
  if (user.value) return true
  toast.add({ title: 'Нужен вход', description: 'Войдите, чтобы сохранять фильмы и оценки.', color: 'warning' })
  return false
}

async function react(signal: 'like' | 'dislike') {
  if (!item.value || !requireLogin()) return
  await data.toggleSignal(item.value.itemId, signal)
  if (signal === 'dislike') await roll()
}

async function markWatched() {
  if (!item.value || !requireLogin()) return
  await data.setWatched(item.value.itemId, !isWatched.value)
}

async function save(status: 'want' | 'watching') {
  if (!item.value || !requireLogin()) return
  await data.setStatus(item.value.itemId, status)
  toast.add({ title: status === 'want' ? 'В список «Хочу посмотреть»' : 'Отмечено «Смотрю»', color: 'success' })
}

// Пропуск — такой же сигнал, как дизлайк: не показывать этот фильм снова.
async function next() {
  if (item.value && user.value && !liked.value && !isWatched.value) {
    await $fetch('/api/feedback', { method: 'POST', body: { itemId: item.value.itemId, signal: 'skip' } })
      .then(() => { data.feedback.value = { ...data.feedback.value, [item.value!.itemId]: 'skip' } })
      .catch(() => {})
  }
  await roll()
}

function openWatch() {
  if (user.value && item.value) data.setWatched(item.value.itemId, true).catch(() => {})
}
</script>

<template>
  <div class="mx-auto max-w-4xl px-4 py-10">
    <div class="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 class="text-3xl font-black tracking-tight">
          Удиви меня
        </h1>
        <p class="mt-1 text-sm text-muted">
          Один фильм из вашего персонального топа — по истории, библиотеке, лайкам и пропускам.
        </p>
      </div>
      <UBadge
        v-if="reason"
        :label="reason === 'profile' ? 'по вашему профилю' : 'популярное сейчас'"
        color="neutral"
        variant="subtle"
      />
    </div>

    <div
      v-if="pending && !item"
      class="grid place-items-center rounded-2xl border border-default bg-elevated py-24"
    >
      <UIcon
        name="i-lucide-loader-circle"
        class="size-8 animate-spin text-primary"
      />
    </div>

    <article
      v-else-if="item"
      class="overflow-hidden rounded-2xl border border-default bg-elevated"
    >
      <div class="flex flex-col sm:flex-row">
        <div class="relative aspect-2/3 w-full shrink-0 overflow-hidden bg-neutral-800 sm:w-64">
          <img
            v-if="!posterFailed"
            :src="poster"
            :alt="item.title"
            class="absolute inset-0 size-full object-cover"
            @error="posterFailed = true"
          >
          <div
            v-else
            class="absolute inset-0 grid place-items-center text-5xl font-black text-white/70"
          >
            {{ item.title.slice(0, 2).toUpperCase() }}
          </div>
          <UBadge
            v-if="isWatched"
            label="просмотрено"
            icon="i-lucide-check"
            color="success"
            class="absolute left-2 top-2"
          />
        </div>

        <div class="flex min-w-0 flex-1 flex-col gap-4 p-5">
          <div>
            <h2 class="text-2xl font-bold leading-tight">
              {{ item.title }}
            </h2>
            <p class="mt-1 text-sm text-muted">
              {{ [item.year, item.rating ? `★ ${item.rating.toFixed(1)}` : null].filter(Boolean).join(' · ') }}
            </p>
          </div>

          <div class="flex flex-wrap gap-1">
            <UBadge
              v-for="genre in genres"
              :key="genre"
              :label="genre"
              color="neutral"
              variant="subtle"
              size="sm"
            />
          </div>

          <div class="flex flex-wrap gap-2">
            <UButton
              :to="watchHref"
              target="_blank"
              rel="noopener nofollow"
              icon="i-lucide-play"
              label="Где смотреть"
              @click="openWatch"
            />
            <UButton
              :icon="isWatched ? 'i-lucide-check-check' : 'i-lucide-check'"
              :label="isWatched ? 'Просмотрено' : 'Отметить просмотренным'"
              :color="isWatched ? 'success' : 'neutral'"
              variant="soft"
              @click="markWatched"
            />
            <UButton
              icon="i-lucide-bookmark-plus"
              label="Хочу посмотреть"
              color="neutral"
              variant="soft"
              @click="save('want')"
            />
            <UButton
              icon="i-lucide-heart"
              :color="liked ? 'error' : 'neutral'"
              :variant="liked ? 'solid' : 'soft'"
              label="Нравится"
              @click="react('like')"
            />
            <UButton
              icon="i-lucide-thumbs-down"
              :color="disliked ? 'warning' : 'neutral'"
              :variant="disliked ? 'solid' : 'soft'"
              label="Не моё"
              @click="react('dislike')"
            />
          </div>

          <p class="mt-auto text-xs text-muted">
            «Не моё» исключает фильм из будущих подборок и сразу предлагает другой.
            Для персональных подборок нужен вход — профиль хранится на сервере.
          </p>
        </div>
      </div>
    </article>

    <div
      v-else
      class="rounded-2xl border border-default bg-elevated p-10 text-center text-muted"
    >
      Не удалось получить рекомендацию. Попробуйте ещё раз.
    </div>

    <div class="mt-5 flex justify-center">
      <UButton
        icon="i-lucide-dices"
        label="Ещё один"
        size="lg"
        :loading="pending"
        @click="next"
      />
    </div>
  </div>
</template>
