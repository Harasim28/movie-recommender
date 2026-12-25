<script setup lang="ts">
const { user, login, register } = useAuth()
const route = useRoute()
const toast = useToast()

const mode = ref<'login' | 'register'>('login')
const username = ref('')
const password = ref('')
const pending = ref(false)

onMounted(async () => {
  const { loadMe } = useAuth()
  await loadMe()
  if (user.value) navigateTo('/profile')
})

async function submit() {
  if (pending.value) return
  const name = username.value.trim()
  if (!/^[a-zA-Z0-9_-]{3,32}$/.test(name)) {
    toast.add({
      title: 'Недопустимый логин',
      description: 'Латинские буквы, цифры, дефис и подчёркивание, от 3 до 32 символов.',
      color: 'warning'
    })
    return
  }
  if (password.value.length < 6) {
    toast.add({ title: 'Пароль слишком короткий', description: 'Минимум 6 символов.', color: 'warning' })
    return
  }
  pending.value = true
  try {
    if (mode.value === 'login') await login(name, password.value)
    else await register(name, password.value)
    toast.add({ title: mode.value === 'login' ? 'С возвращением' : 'Аккаунт создан', color: 'success' })
    await navigateTo(typeof route.query.redirect === 'string' ? route.query.redirect : '/profile')
  } catch (error: unknown) {
    const status = (error as { statusCode?: number })?.statusCode
    const serverText = (error as { data?: { error?: string } })?.data?.error
    toast.add({
      title: status === 409 ? 'Логин занят' : status === 401 ? 'Неверный логин или пароль' : 'Ошибка входа',
      description: status === 409
        ? 'Выберите другой логин.'
        : serverText === 'Invalid username'
          ? 'Логин: латиница, цифры, дефис и подчёркивание, от 3 до 32 символов.'
          : serverText === 'Invalid password'
            ? 'Пароль не короче 6 символов.'
            : 'Проверьте данные и попробуйте снова.',
      color: 'error'
    })
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <div class="mx-auto flex max-w-md flex-col justify-center px-4 py-16">
    <UCard>
      <template #header>
        <h1 class="text-2xl font-bold">
          {{ mode === 'login' ? 'Вход' : 'Регистрация' }}
        </h1>
        <p class="mt-1 text-sm text-muted">
          Профиль хранится на сервере: библиотека, история и оценки доступны с любого устройства.
        </p>
      </template>

      <form
        class="space-y-4"
        @submit.prevent="submit"
      >
        <UFormField label="Логин">
          <UInput
            v-model="username"
            icon="i-lucide-user"
            autocomplete="username"
            placeholder="Например: alex"
            class="w-full"
          />
        </UFormField>
        <UFormField label="Пароль">
          <UInput
            v-model="password"
            type="password"
            icon="i-lucide-lock"
            :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            placeholder="Минимум 6 символов"
            class="w-full"
          />
        </UFormField>

        <UButton
          type="submit"
          :label="mode === 'login' ? 'Войти' : 'Создать аккаунт'"
          :loading="pending"
          block
          size="lg"
        />
      </form>

      <template #footer>
        <button
          type="button"
          class="text-sm text-primary hover:underline"
          @click="mode = mode === 'login' ? 'register' : 'login'"
        >
          {{ mode === 'login' ? 'Нет аккаунта? Зарегистрироваться' : 'Уже есть аккаунт? Войти' }}
        </button>
      </template>
    </UCard>
  </div>
</template>
