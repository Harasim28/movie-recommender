<script setup lang="ts">
useHead({
  meta: [
    { name: 'viewport', content: 'width=device-width, initial-scale=1' }
  ],
  link: [
    { rel: 'icon', href: '/favicon.ico' }
  ],
  htmlAttrs: {
    lang: 'ru',
    class: 'dark'
  }
})

const title = 'КиноВектор — подбор фильмов и сериалов'
const description = 'Подборка фильмов и сериалов по вашим предпочтениям: история просмотра, лайки и библиотека.'

const { user, loadMe } = useAuth()
onMounted(() => loadMe())

useSeoMeta({
  title,
  description,
  ogTitle: title,
  ogDescription: description
})
</script>

<template>
  <UApp>
    <UHeader>
      <template #left>
        <NuxtLink
          to="/"
          class="focus-visible:outline-3 outline-primary/25 rounded-md p-1 -ms-1 flex items-center gap-2 font-bold text-lg"
        >
          <UIcon
            name="i-lucide-film"
            class="size-6 text-primary"
          />
          КиноВектор
        </NuxtLink>
      </template>

      <template #right>
        <div class="flex items-center gap-2">
          <UButton
            to="/surprise"
            label="Удиви меня"
            icon="i-lucide-dices"
            color="primary"
            variant="solid"
            size="sm"
          />
          <UButton
            :to="user ? '/profile' : '/login'"
            :label="user ? user.username : 'Войти'"
            :icon="user ? 'i-lucide-user-round' : 'i-lucide-log-in'"
            color="neutral"
            variant="outline"
            size="sm"
          />
        </div>
      </template>
    </UHeader>

    <UMain>
      <NuxtPage />
    </UMain>

    <USeparator icon="i-lucide-clapperboard" />

    <UFooter>
      <div class="space-y-1">
        <p class="text-sm text-muted">
          КиноВектор — подбор фильмов и сериалов по истории просмотра, библиотеке и оценкам. Профиль хранится на сервере. © {{ new Date().getFullYear() }}
        </p>
        <p class="text-xs text-muted">
          This product uses the TMDB API but is not endorsed or certified by TMDB. Данные Кинопоиска — через Kinopoisk API Unofficial.
        </p>
      </div>
    </UFooter>
  </UApp>
</template>
