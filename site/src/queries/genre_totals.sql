-- genre_totals(as_of, measure, limit, offset, genre_id)
--
-- Each genre's total on a date, ranked: what its films earned.
--   $1 as_of     DATE ('YYYY-MM-DD')
--   $2 measure   'nominal' | 'cpi' | 'admissions'
--   $3 limit     $4 offset: paging
--   $5 genre_id  only this genre (NULL: every genre). That's its rank and total among `peers`
--                genres with a total on that date.
--
-- A film counts in full for each of its genres (title_genres.parquet), so a film in three genres
-- counts for all three. A genre's total is the sum, over its films, of each film's latest total on
-- or before the date (leaderboard.sql's value, baseline included, found the same way as
-- company_totals.sql). `films` counts those films. Ties share a rank.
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
tagged AS (
    SELECT DISTINCT title_id, genre_id FROM title_genres
),
totals AS (
    SELECT g.genre_id, sum(l.value) AS value, count(*) AS films
    FROM tagged AS g
    JOIN latest AS l USING (title_id)
    JOIN titles AS t USING (title_id)
    WHERE l.value IS NOT NULL
    GROUP BY g.genre_id
),
ranked AS (
    SELECT *, RANK() OVER (ORDER BY value DESC) AS rank, count(*) OVER () AS peers
    FROM totals
)
SELECT r.rank, r.genre_id, g.name, r.value, r.films, r.peers
FROM ranked AS r
LEFT JOIN genres AS g USING (genre_id)
WHERE CAST($5 AS VARCHAR) IS NULL OR r.genre_id = CAST($5 AS VARCHAR)
ORDER BY r.rank, g.name, r.genre_id
LIMIT CAST($3 AS BIGINT) OFFSET CAST($4 AS BIGINT)
