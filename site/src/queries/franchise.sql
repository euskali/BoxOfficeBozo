-- franchise(franchise_id)
--
-- One franchise (franchises.parquet) and how many films here are in it, then any other franchises
-- with the same name (its namesakes, earliest films first).
--   $1 franchise_id  a Wikidata QID
--
-- also: the other Wikidata items with exactly these films, space-separated (the Star Wars film
-- series and the Star Wars franchise are one franchise here). first_year and last_year span the
-- franchise's films here (any date). shared_name: another franchise has the same name;
-- same_years: one of those has the same span too, so only the ID tells them apart.
WITH known AS (
    SELECT f.franchise_id, f.name, f.also, min(t.year) AS first_year, max(t.year) AS last_year
    FROM franchises AS f
    LEFT JOIN title_franchises AS tf USING (franchise_id)
    LEFT JOIN titles AS t USING (title_id)
    GROUP BY f.franchise_id, f.name, f.also
),
told AS (
    SELECT *,
           name IS NOT NULL AND count(*) OVER (PARTITION BY name) > 1 AS shared_name,
           name IS NOT NULL AND count(*) OVER (PARTITION BY name, first_year, last_year) > 1 AS same_years
    FROM known
)
SELECT k.franchise_id, k.name, k.also,
       (SELECT count(DISTINCT tf.title_id) FROM title_franchises AS tf WHERE tf.franchise_id = k.franchise_id) AS films,
       k.first_year, k.last_year, k.shared_name, k.same_years
FROM told AS k
WHERE k.franchise_id = CAST($1 AS VARCHAR)
   OR k.name = (SELECT name FROM franchises WHERE franchise_id = CAST($1 AS VARCHAR))
ORDER BY k.franchise_id <> CAST($1 AS VARCHAR), k.first_year NULLS LAST, k.franchise_id
