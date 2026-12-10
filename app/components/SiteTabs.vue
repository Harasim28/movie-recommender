<script setup lang="ts">
const route = useRoute()

const tabs = [
  { label: 'Подбор', to: '/', icon: 'i-lucide-sliders-horizontal' },
  { label: 'Чат', to: '/chat', icon: 'i-lucide-message-circle' }
]

const isActive = (to: string) => route.path === to
</script>

<template>
  <nav class="flex justify-center">
    <div class="inline-flex gap-1 rounded-full border border-default bg-elevated/60 p-1 backdrop-blur">
      <NuxtLink
        v-for="tab in tabs"
        :key="tab.to"
        :to="tab.to"
        class="inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-medium transition"
        :class="isActive(tab.to) ? 'bg-primary text-inverted shadow' : 'text-muted hover:text-default'"
      >
        <UIcon
          :name="tab.icon"
          class="size-4"
        />
        {{ tab.label }}
      </NuxtLink>
    </div>
  </nav>
</template>
