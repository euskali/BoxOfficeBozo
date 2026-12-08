-- film_franchises(title_id)
--
-- The franchises a film is in (title_franchises.parquet), the biggest (most films here) first:
-- the Marvel Cinematic Universe, then the Avengers films.
--   $1 title_id
--
-- films counts each franchise's films here (any date). first_year and last_year span them.
-- shared_name: another franchise has the same name; same_years: one of those has the same span
-- too, so only the ID tells them apart.
WITH known AS (
    SELECT f.franchise_id, f.name, count(DISTINCT tf.title_id) AS films, min(t.year) AS first_year,
           max(t.year) AS last_year
    FROM franchises AS f
    LEFT JOIN title_franchises AS tf USING (franchise_id)
    LEFT JOIN titles AS t USING (title_id)
    GROUP BY f.franchise_id, f.name
),
told AS (
    SELECT *,
           name IS NOT NULL AND count(*) OVER (PARTITION BY name) > 1 AS shared_name,
           name IS NOT NULL AND count(*) OVER (PARTITION BY name, first_year, last_year) > 1 AS same_years
    FROM known
)
SELECT DISTINCT tf.franchise_id, f.name, f.films, f.first_year, f.last_year, f.shared_name, f.same_years
FROM title_franchises AS tf
LEFT JOIN told AS f USING (franchise_id)
WHERE tf.title_id = CAST($1 AS VARCHAR)
ORDER BY f.films DESC NULLS LAST, f.name NULLS LAST, tf.franchise_id
