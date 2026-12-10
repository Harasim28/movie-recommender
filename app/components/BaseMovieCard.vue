<script setup lang="ts">
// Карточка фильма вне витрины: данные тянутся с /api/movie/{itemId} —
// ПоискКино (русское название, описание, постер) с фолбэком на MovieLens.

interface MovieCardData {
  itemId: number
  title: string
  originalTitle: string
  year: number | null
  overview: string
  posterUrl: string | null
  rating: number | null
  genres: string[]
  runtime: number | null
}

const props = defineProps<{ itemId: number, why?: string }>()

const card = ref<MovieCardData | null>(null)
const pending = ref(true)
const posterFailed = ref(false)

onMounted(async () => {
  try {
    const data = await $fetch<{ ok: boolean, card: MovieCardData | null }>(`/api/movie/${props.itemId}`)
    card.value = data.ok ? data.card : null
  } catch {
    card.value = null
  } finally {
    pending.value = false
  }
})

const hue = computed(() => {
  let hash = 0
  for (const char of String(props.itemId)) hash = (hash * 31 + char.charCodeAt(0)) % 360
  return hash
})
</script>

<template>
  <article class="flex flex-col overflow-hidden rounded-xl border border-default bg-elevated">
    <div
      class="relative aspect-2/3 overflow-hidden"
      :style="{ background: `linear-gradient(140deg, hsl(${hue} 55% 25%), hsl(${(hue + 40) % 360} 45% 12%))` }"
    >
      <ClientOnly>
        <img
          v-if="card?.posterUrl && !posterFailed"
          :src="card.posterUrl"
          :alt="card.title"
          loading="lazy"
          referrerpolicy="no-referrer"
          class="absolute inset-0 size-full object-cover"
          @error="posterFailed = true"
        >
      </ClientOnly>
      <div
        v-if="pending"
        class="absolute inset-0 grid place-items-center"
      >
        <UIcon
          name="i-lucide-loader-circle"
          class="size-6 animate-spin text-white/70"
        />
      </div>
      <span
        v-if="card?.rating"
        class="absolute right-2 top-2 rounded-md bg-black/70 px-1.5 py-0.5 text-xs font-bold text-warning"
      >
        ★ {{ card.rating.toFixed(1) }}
      </span>
    </div>

    <div class="flex flex-1 flex-col gap-2 p-3">
      <h3 class="text-base font-bold leading-tight">
        {{ card?.title || 'Загрузка…' }}
      </h3>
      <p
        v-if="card"
        class="text-xs text-muted"
      >
        {{ [card.year, card.runtime ? `${card.runtime} мин` : null].filter(Boolean).join(' · ') }}
      </p>
      <div
        v-if="card?.genres.length"
        class="flex flex-wrap gap-1"
      >
        <span
          v-for="genre in card.genres.slice(0, 4)"
          :key="genre"
          class="rounded-full bg-default px-2 py-0.5 text-[11px] text-muted"
        >{{ genre }}</span>
      </div>
      <p
        v-if="card?.overview"
        class="line-clamp-4 text-sm text-muted"
      >
        {{ card.overview }}
      </p>
      <p
        v-if="why"
        class="mt-auto rounded-lg bg-primary/10 p-2 text-xs text-primary"
      >
        {{ why }}
      </p>
    </div>
  </article>
</template>
