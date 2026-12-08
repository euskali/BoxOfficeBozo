-- film_genres(title_id)
--
-- A film's genres (title_genres.parquet), with names, alphabetically.
--   $1 title_id
SELECT DISTINCT tg.genre_id, g.name
FROM title_genres AS tg
LEFT JOIN genres AS g USING (genre_id)
WHERE tg.title_id = CAST($1 AS VARCHAR)
ORDER BY g.name NULLS LAST, tg.genre_id
