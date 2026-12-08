-- genre(genre_id)
--
-- One genre (genres.parquet) and how many films here have it, with the years they span.
--   $1 genre_id
SELECT g.genre_id, g.name, count(DISTINCT tg.title_id) AS films, min(t.year) AS first_year, max(t.year) AS last_year
FROM genres AS g
LEFT JOIN title_genres AS tg USING (genre_id)
LEFT JOIN titles AS t USING (title_id)
WHERE g.genre_id = CAST($1 AS VARCHAR)
GROUP BY g.genre_id, g.name
