-- studio_totals(as_of, measure, limit, offset, studio_id)
--
-- Each studio's total on a date, ranked: what the films it released earned on the charts here.
--   $1 as_of      DATE ('YYYY-MM-DD')
--   $2 measure    'nominal' | 'cpi' | 'admissions'
--   $3 limit      $4 offset: paging
--   $5 studio_id  only this studio (NULL: every studio). That's its rank and total among `peers`
--                 studios with a total on that date.
--
-- A release counts for the studio its distributor counts toward (studios.parquet: one company
-- across its renames, see boffo_etl/studios.py). A studio's total is the sum, over its
-- releases, of each release's latest total on or before the date (release_cume.parquet: what it
-- earned on these charts, so not a pre-1982 baseline or a late run's earlier money). `films`
-- counts the titles among them (a re-release of a film the studio released before counts once).
-- `names` is how many distributor names it charted under by then. Ties share a rank.
WITH latest AS (
    SELECT release_id,
           CASE CAST($2 AS VARCHAR)
               WHEN 'nominal' THEN CAST(arg_max_null(cume_nominal, as_of) AS DOUBLE)
               WHEN 'cpi' THEN arg_max_null(cume_cpi, as_of)
               WHEN 'admissions' THEN arg_max_null(cume_admissions, as_of)
               ELSE error('unknown measure: ' || CAST($2 AS VARCHAR))
           END AS value
    FROM release_cume
    WHERE as_of <= CAST($1 AS DATE)
    GROUP BY release_id
),
totals AS (
    SELECT s.studio_id, any_value(s.studio) AS studio, sum(l.value) AS value,
           count(DISTINCT coalesce(r.title_id, r.release_id)) AS films,
           count(DISTINCT r.distributor) AS names
    FROM latest AS l
    JOIN releases AS r USING (release_id)
    JOIN studios AS s ON s.distributor = r.distributor
    WHERE l.value IS NOT NULL
    GROUP BY s.studio_id
),
ranked AS (
    SELECT *, RANK() OVER (ORDER BY value DESC) AS rank, count(*) OVER () AS peers
    FROM totals
)
SELECT rank, studio_id, studio, value, films, names, peers
FROM ranked
WHERE CAST($5 AS VARCHAR) IS NULL OR studio_id = CAST($5 AS VARCHAR)
ORDER BY rank, studio_id
LIMIT CAST($3 AS BIGINT) OFFSET CAST($4 AS BIGINT)
