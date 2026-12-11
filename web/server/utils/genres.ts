// Жанры витрины русские, MovieLens — английские: общий перевод для подбора.
export const GENRE_MAP: Record<string, string> = {
  драма: 'Drama', фантастика: 'Sci-Fi', криминал: 'Crime', триллер: 'Thriller',
  боевик: 'Action', детектив: 'Mystery', комедия: 'Comedy', приключения: 'Adventure',
  мелодрама: 'Romance', фэнтези: 'Fantasy', ужасы: 'Horror', анимация: 'Animation',
  исторический: 'History', вестерн: 'Western', музыка: 'Musical', мюзикл: 'Musical',
  военный: 'War', нуар: 'Film-Noir', семейный: 'Children', детский: 'Children',
  документальный: 'Documentary', мультфильм: 'Animation'
}

export function toMovieLensGenres(genres: readonly string[]): string[] {
  const mapped = genres.map(genre => GENRE_MAP[genre.trim().toLowerCase()] ?? genre)
  return [...new Set(mapped)]
}
