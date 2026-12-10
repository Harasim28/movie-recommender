// https://nuxt.com/docs/api/configuration/nuxt-config
export default defineNuxtConfig({
  modules: [
    '@nuxt/eslint',
    '@nuxt/ui'
  ],

  devtools: {
    enabled: true
  },

  css: ['~/assets/css/main.css'],

  ui: {
    eslint: {
      rules: {
        'no-unknown-classes': 'error',
        'no-conflicting-classes': 'error',
        'no-palette-colors': 'error'
      }
    }
  },

  // Бэкенд-рекомендатель: POST /recommend/by-profile (FastAPI, ~/Study/movie-recommender).
  runtimeConfig: {
    movieApi: process.env.NUXT_MOVIE_API || 'http://127.0.0.1:8000',
    // Чат-консультант: Ollama Cloud (ключ только на сервере, в браузер не уходит).
    ollamaKey: process.env.OLLAMA_API_KEY || '',
    ollamaBase: process.env.OLLAMA_BASE_URL || 'https://ollama.com',
    chatModel: process.env.CHAT_MODEL || 'deepseek-v4.1-flash:cloud',
    // Транскрипты диалогов в ~/AI/logs/kinovector-chat.jsonl (CHAT_LOG=0 выключает).
    chatLog: process.env.CHAT_LOG !== '0'
  },

  routeRules: {
    '/': { prerender: true }
  },

  compatibilityDate: '2026-06-30',

  eslint: {
    config: {
      stylistic: {
        commaDangle: 'never',
        braceStyle: '1tbs'
      }
    }
  }
})
