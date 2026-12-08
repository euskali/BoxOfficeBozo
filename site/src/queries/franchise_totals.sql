-- franchise_totals(as_of, measure, limit, offset, franchise_id)
--
-- Each franchise's total on a date, ranked: what its films earned.
--   $1 as_of         DATE ('YYYY-MM-DD')
--   $2 measure       'nominal' | 'cpi' | 'admissions'
--   $3 limit         $4 offset: paging
--   $5 franchise_id  only this franchise (NULL: every franchise). That's its rank and total among
--                    `peers` franchises on that date.
--
-- A franchise (franchises.parquet, from Wikidata's P179 part of the series and P8345 media
-- franchise: see boffo_etl.sources.credits.franchise_groups) is ranked once two of its films have a
-- total by the date: before the second film there's a film, not a franchise. A film counts in full
-- for each franchise it's in (Avengers: Endgame for the Avengers films and for the Marvel Cinematic
-- Universe). A franchise's total is the sum, over its films, of each film's latest total on or
-- before the date (leaderboard.sql's value, found the same way, as company_totals.sql adds up a
-- company's). `films` counts those films. Ties share a rank.
--
-- first_year and last_year span the franchise's films here (any date). shared_name: another
-- franchise has the same name; same_years: one of those has the same span too, so only the ID
-- tells them apart.
WITH latest AS (
    SELECT title_id,
           CASE CAST($2 AS VARCHAR)
               WHEN 'nominal' THEN CAST(arg_max_null(cume_nominal, as_of) AS DOUBLE)
               WHEN 'cpi' THEN arg_max_null(cume_cpi, as_of)
               WHEN 'admissions' THEN arg_max_null(cume_admissions, as_of)
               ELSE error('unknown measure: ' || CAST($2 AS VARCHAR))
           END AS value
    FROM title_cume
    WHERE as_of <= CAST($1 AS DATE)
    GROUP BY title_id
),
member AS (
    SELECT DISTINCT title_id, franchise_id FROM title_franchises
),
totals AS (
    SELECT m.franchise_id, sum(l.value) AS value, count(*) AS films
    FROM member AS m
    JOIN latest AS l USING (title_id)
    JOIN titles AS t USING (title_id)
    WHERE l.value IS NOT NULL
    GROUP BY m.franchise_id
    HAVING count(*) >= 2
),
ranked AS (
    SELECT *, RANK() OVER (ORDER BY value DESC) AS rank, count(*) OVER () AS peers
    FROM totals
),
-- Franchises that share a name, with the years of each one's films here, which tell them apart
-- unless they're the same too.
known AS (
    SELECT f.franchise_id, f.name, min(t.year) AS first_year, max(t.year) AS last_year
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
SELECT r.rank, r.franchise_id, f.name, r.value, r.films, r.peers, f.first_year, f.last_year, f.shared_name,
       f.same_years
FROM ranked AS r
LEFT JOIN told AS f USING (franchise_id)
WHERE CAST($5 AS VARCHAR) IS NULL OR r.franchise_id = CAST($5 AS VARCHAR)
ORDER BY r.rank, r.franchise_id
LIMIT CAST($3 AS BIGINT) OFFSET CAST($4 AS BIGINT)
