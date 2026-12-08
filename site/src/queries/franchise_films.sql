-- franchise_films(franchise_id, as_of, measure, limit, offset)
--
-- A franchise's films with their totals on a date, biggest first.
--   $1 franchise_id
--   $2 as_of         DATE ('YYYY-MM-DD')
--   $3 measure       'nominal' | 'cpi' | 'admissions'
--   $4 limit         $5 offset: paging
--
-- value is the film's latest total on or before the date (leaderboard.sql's), the amount
-- franchise_totals.sql adds up; a film with no total by then is left out. rank is among the
-- franchise's films (ties share it) and `matching` counts them. baseline says the total includes a
-- pre-1982 figure (baseline_is_rental: rentals, not grosses).
WITH latest AS (
    SELECT title_id,
           CASE CAST($3 AS VARCHAR)
               WHEN 'nominal' THEN CAST(arg_max_null(cume_nominal, as_of) AS DOUBLE)
               WHEN 'cpi' THEN arg_max_null(cume_cpi, as_of)
               WHEN 'admissions' THEN arg_max_null(cume_admissions, as_of)
               ELSE error('unknown measure: ' || CAST($3 AS VARCHAR))
           END AS value,
           arg_max_null(baseline, as_of) AS baseline
    FROM title_cume
    WHERE as_of <= CAST($2 AS DATE)
    GROUP BY title_id
),
mine AS (
    SELECT DISTINCT title_id FROM title_franchises WHERE franchise_id = CAST($1 AS VARCHAR)
)
SELECT RANK() OVER (ORDER BY l.value DESC) AS rank, t.title_id, t.title, t.year, l.value, l.baseline,
       t.baseline_is_rental, count(*) OVER () AS matching
FROM mine AS m
JOIN latest AS l USING (title_id)
JOIN titles AS t USING (title_id)
WHERE l.value IS NOT NULL
ORDER BY rank, t.release_date NULLS LAST, t.title_id
LIMIT CAST($4 AS BIGINT) OFFSET CAST($5 AS BIGINT)
