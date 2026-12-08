/** How a film gets its genres (etl/boffo_etl/genres.py), for the genre pages' data notes. */
export const GENRE_NOTES = `DATA NOTES
==========
* Genres are Box Office Mojo's. For films up to
  2016 that's the one genre its old site gave
  each film, sometimes two words like "Sci-Fi
  Action" or "Romantic Comedy". Those count for
  both genres (Romantic as Romance). For newer
  films its pages list every genre that fits,
  often four or five, so they count for more.
* Unknown, Foreign, IMAX, Period and Epic aren't
  genres here. A film with nothing else counts
  for no genre.
* A film counts in full for each of its genres,
  pre-1982 total included where we have one.
* Ties share a rank.`
