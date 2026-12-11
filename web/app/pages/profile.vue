<script setup lang="ts">
import type { LibraryStatus } from '~/composables/useUserData'
import { genreList } from '~/utils/ml'

interface BatchItem {
  itemId: string
  title: string
  year: number | null
  genres: string | string[]
  posterUrl: string
}

const { user, loadMe, logout } = useAuth()
const data = useUserData()
const toast = useToast()

const tab = ref<'library' | 'history'>('library')
const titles = ref<Record<string, BatchItem>>({})
const history = ref<{ itemId: string, source: string, watchedAt: string }[]>([])
const loading = ref(true)

const statusLabels: Record<LibraryStatus, string> = {
  want: 'Хочу посмотреть',
  watching: 'Смотрю',
  watched: 'Просмотрено'
}

onMounted(async () => {
  await loadMe()
  if (!user.value) {
    await navigateTo('/login?redirect=/profile')
    return
  }
  await Promise.all([data.ensure(true), loadHistory()])
  await loadTitles()
  loading.value = false
})

async function loadHistory() {
  try {
    const response = await $fetch<{ items: { itemId: string, source: string, watchedAt: string }[] }>('/api/history?limit=50')
    history.value = response.items
  } catch {
    history.value = []
  }
}

async function loadTitles() {
  const ids = [...new Set([...Object.keys(data.library.value), ...history.value.map(h => h.itemId)])]
  if (!ids.length) {
    titles.value = {}
    return
  }
  try {
    const response = await $fetch<{ items: BatchItem[] }>(`/api/items-batch?ids=${encodeURIComponent(ids.join(','))}`)
    titles.value = Object.fromEntries(response.items.map(i => [i.itemId, i]))
  } catch {
    titles.value = {}
  }
}

const libraryRows = computed(() => Object.entries(data.library.value)
  .map(([itemId, status]) => ({ itemId, status, meta: titles.value[itemId] }))
  .sort((a, b) => a.status.localeCompare(b.status)))

const historyRows = computed(() => history.value.map(row => ({ ...row, meta: titles.value[row.itemId] })))

async function changeStatus(itemId: string, status: LibraryStatus) {
  try {
    await data.setStatus(itemId, status)
  } catch {
    toast.add({ title: 'Не удалось обновить статус', color: 'error' })
  }
}

async function remove(itemId: string) {
  try {
    await data.remove(itemId)
  } catch {
    toast.add({ title: 'Не удалось удалить', color: 'error' })
  }
}

async function signOut() {
  await logout()
  data.reset()
  await navigateTo('/')
}

function posterOf(meta?: BatchItem) {
  return meta?.posterUrl || ''
}
</script>

<template>
  <div class="mx-auto max-w-4xl px-4 py-10">
    <div class="mb-6 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-3xl font-black tracking-tight">
          {{ user?.username || 'Профиль' }}
        </h1>
        <p class="mt-1 text-sm text-muted">
          Библиотека, история и настройки — всё на сервере.
        </p>
      </div>
      <UButton
        label="Выйти"
        icon="i-lucide-log-out"
        color="neutral"
        variant="outline"
        @click="signOut"
      />
    </div>

    <div class="mb-5 flex gap-2">
      <UButton
        label="Библиотека"
        icon="i-lucide-library"
        :color="tab === 'library' ? 'primary' : 'neutral'"
        :variant="tab === 'library' ? 'solid' : 'outline'"
        @click="tab = 'library'"
      />
      <UButton
        label="История"
        icon="i-lucide-history"
        :color="tab === 'history' ? 'primary' : 'neutral'"
        :variant="tab === 'history' ? 'solid' : 'outline'"
        @click="tab = 'history'"
      />
    </div>

    <div
      v-if="loading"
      class="grid place-items-center rounded-xl border border-default py-16"
    >
      <UIcon
        name="i-lucide-loader-circle"
        class="size-7 animate-spin text-primary"
      />
    </div>

    <template v-else-if="tab === 'library'">
      <p
        v-if="!libraryRows.length"
        class="rounded-xl border border-default p-10 text-center text-muted"
      >
        Библиотека пуста. Отметьте фильм на странице «Удиви меня» или в карточке.
      </p>
      <ul
        v-else
        class="space-y-2"
      >
        <li
          v-for="row in libraryRows"
          :key="row.itemId"
          class="flex items-center gap-3 rounded-xl border border-default bg-elevated p-3"
        >
          <div class="h-20 w-14 shrink-0 overflow-hidden rounded-md bg-neutral-800">
            <img
              v-if="posterOf(row.meta)"
              :src="posterOf(row.meta)"
              :alt="row.meta?.title || row.itemId"
              loading="lazy"
              class="size-full object-cover"
            >
          </div>
          <div class="min-w-0 flex-1">
            <p class="truncate font-semibold">
              {{ row.meta?.title || row.itemId }}
            </p>
            <p class="text-xs text-muted">
              {{ [row.meta?.year, genreList(row.meta?.genres).slice(0, 2).join(', ')].filter(Boolean).join(' · ') }}
            </p>
            <div class="mt-2 flex flex-wrap gap-1">
              <UButton
                v-for="(label, value) in statusLabels"
                :key="value"
                :label="label"
                size="xs"
                :color="row.status === value ? 'primary' : 'neutral'"
                :variant="row.status === value ? 'solid' : 'soft'"
                @click="changeStatus(row.itemId, value as LibraryStatus)"
              />
            </div>
          </div>
          <UButton
            icon="i-lucide-trash-2"
            color="neutral"
            variant="ghost"
            size="sm"
            aria-label="Удалить из библиотеки"
            @click="remove(row.itemId)"
          />
        </li>
      </ul>
    </template>

    <template v-else>
      <p
        v-if="!historyRows.length"
        class="rounded-xl border border-default p-10 text-center text-muted"
      >
        История пуста: она пополняется, когда вы открываете «Где смотреть».
      </p>
      <ul
        v-else
        class="space-y-2"
      >
        <li
          v-for="row in historyRows"
          :key="row.itemId + row.watchedAt"
          class="flex items-center gap-3 rounded-xl border border-default bg-elevated p-3"
        >
          <div class="h-16 w-11 shrink-0 overflow-hidden rounded-md bg-neutral-800">
            <img
              v-if="posterOf(row.meta)"
              :src="posterOf(row.meta)"
              :alt="row.meta?.title || row.itemId"
              loading="lazy"
              class="size-full object-cover"
            >
          </div>
          <div class="min-w-0 flex-1">
            <p class="truncate font-semibold">
              {{ row.meta?.title || row.itemId }}
            </p>
            <p class="text-xs text-muted">
              {{ new Date(row.watchedAt).toLocaleString('ru-RU') }} · {{ row.source }}
            </p>
          </div>
        </li>
      </ul>
    </template>
  </div>
</template>
