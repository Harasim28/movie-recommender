export type LibraryStatus = 'want' | 'watching' | 'watched'
export type FeedbackSignal = 'like' | 'dislike' | 'skip'

export interface LibraryEntry {
  itemId: string
  status: LibraryStatus
  addedAt?: string
  updatedAt?: string
}

// Общее состояние пользовательских данных: библиотека и реакции.
// Карточки на странице не должны делать по запросу на каждую плитку.
export function useUserData() {
  const library = useState<Record<string, LibraryStatus>>('ud-library', () => ({}))
  const feedback = useState<Record<string, FeedbackSignal>>('ud-feedback', () => ({}))
  const loaded = useState<boolean>('ud-loaded', () => false)
  const pending = useState<boolean>('ud-pending', () => false)

  async function ensure(force = false) {
    if (loaded.value && !force) return
    pending.value = true
    try {
      const [lib, fb] = await Promise.all([
        $fetch<{ items: LibraryEntry[] }>('/api/library').catch(() => ({ items: [] as LibraryEntry[] })),
        $fetch<{ items: { itemId: string, signal: FeedbackSignal }[] }>('/api/feedback').catch(() => ({ items: [] }))
      ])
      library.value = Object.fromEntries(lib.items.map(i => [i.itemId, i.status]))
      feedback.value = Object.fromEntries(fb.items.map(i => [i.itemId, i.signal]))
      loaded.value = true
    } finally {
      pending.value = false
    }
  }

  function reset() {
    library.value = {}
    feedback.value = {}
    loaded.value = false
  }

  const statusOf = (itemId: string) => library.value[itemId] ?? null
  const signalOf = (itemId: string) => feedback.value[itemId] ?? null
  const watched = (itemId: string) => library.value[itemId] === 'watched'

  async function setStatus(itemId: string, status: LibraryStatus) {
    await $fetch('/api/library', { method: 'POST', body: { itemId, status } })
    library.value = { ...library.value, [itemId]: status }
  }

  async function remove(itemId: string) {
    await $fetch(`/api/library/${encodeURIComponent(itemId)}`, { method: 'DELETE' })
    library.value = Object.fromEntries(Object.entries(library.value).filter(([key]) => key !== itemId)) as Record<string, LibraryStatus>
  }

  async function setWatched(itemId: string, value = true) {
    if (value) {
      await $fetch('/api/watch', { method: 'POST', body: { itemId, source: 'ui' } })
      library.value = { ...library.value, [itemId]: 'watched' }
    } else {
      await $fetch(`/api/watch/${encodeURIComponent(itemId)}`, { method: 'DELETE' })
      library.value = Object.fromEntries(Object.entries(library.value).filter(([key, status]) => key !== itemId || status !== 'watched')) as Record<string, LibraryStatus>
    }
  }

  async function toggleSignal(itemId: string, signal: FeedbackSignal) {
    const current = feedback.value[itemId]
    if (current === signal) {
      await $fetch(`/api/feedback/${encodeURIComponent(itemId)}?signal=${signal}`, { method: 'DELETE' })
      feedback.value = Object.fromEntries(Object.entries(feedback.value).filter(([key]) => key !== itemId)) as Record<string, FeedbackSignal>
    } else {
      await $fetch('/api/feedback', { method: 'POST', body: { itemId, signal } })
      feedback.value = { ...feedback.value, [itemId]: signal }
    }
  }

  return {
    library, feedback, loaded, pending,
    ensure, reset, statusOf, signalOf, watched,
    setStatus, remove, setWatched, toggleSignal
  }
}
