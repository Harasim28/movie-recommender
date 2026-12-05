export interface WatchService {
  id: string
  name: string
  hint?: string
  build(q: { ru: string, en?: string, year: number }): string
}

/**
 * Ссылки — только статические поисковые URL: браузер открывает поиск,
 * наличие тайтла пользователь проверяет на месте. Никаких фетчей и iframes.
 * Форматы ivi/okko/justwatch проверены (HTTP 200); kinopoisk/netflix/prime/imdb
 * закрыты от ботов, но форматы стандартные; megogo недоступен из нашей сети.
 */
export const WATCH_SERVICES: WatchService[] = [
  {
    id: 'kinopoisk',
    name: 'Кинопоиск',
    hint: 'год учитывается в запросе',
    build: ({ ru, year }) => `https://www.kinopoisk.ru/index.php?kp_query=${encodeURIComponent(`${ru} ${year}`)}`
  },
  {
    id: 'ivi',
    name: 'Иви',
    build: ({ ru }) => `https://www.ivi.ru/search?query=${encodeURIComponent(ru)}`
  },
  {
    id: 'okko',
    name: 'Okko',
    build: ({ ru }) => `https://okko.tv/search/${encodeURIComponent(ru)}`
  },
  {
    id: 'justwatch',
    name: 'JustWatch',
    hint: 'агрегатор по всем платформам',
    build: ({ ru }) => `https://www.justwatch.com/ru?q=${encodeURIComponent(ru)}`
  },
  {
    id: 'netflix',
    name: 'Netflix',
    hint: 'поиск по оригинальному названию',
    build: ({ ru, en }) => `https://www.netflix.com/search?q=${encodeURIComponent(en ?? ru)}`
  },
  {
    id: 'prime',
    name: 'Prime Video',
    build: ({ ru, en }) => `https://www.primevideo.com/search/?phrase=${encodeURIComponent(en ?? ru)}`
  },
  {
    id: 'imdb',
    name: 'IMDb',
    hint: 'поиск по разделу títulos (s=tt)',
    build: ({ ru, en }) => `https://www.imdb.com/find/?q=${encodeURIComponent(en ?? ru)}&s=tt`
  },
  {
    // формат не проверен из нашей сети — сохранён стандартный
    id: 'megogo',
    name: 'Мегого',
    build: ({ ru }) => `https://megogo.net/ru/search?query=${encodeURIComponent(ru)}`
  }
]
