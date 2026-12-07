-- studio_releases(studio_id, as_of, measure, limit, offset)
--
-- A studio's releases with their totals on a date, biggest first.
--   $1 studio_id
--   $2 as_of      DATE ('YYYY-MM-DD')
--   $3 measure    'nominal' | 'cpi' | 'admissions'
--   $4 limit      $5 offset: paging
--
-- value is the release's latest total on or before the date (release_cume.parquet), the amount
-- studio_totals.sql adds up; a release that hadn't charted by then is left out. rank is among
-- the studio's releases (ties share it) and `matching` counts them. distributor is the name it
-- charted under; title is the film's (the release's own, as charted, when it has no film).
WITH latest AS (
    SELECT release_id,
           CASE CAST($3 AS VARCHAR)
               WHEN 'nominal' THEN CAST(arg_max_null(cume_nominal, as_of) AS DOUBLE)
               WHEN 'cpi' THEN arg_max_null(cume_cpi, as_of)
               WHEN 'admissions' THEN arg_max_null(cume_admissions, as_of)
               ELSE error('unknown measure: ' || CAST($3 AS VARCHAR))
           END AS value
    FROM release_cume
    WHERE as_of <= CAST($2 AS DATE)
    GROUP BY release_id
),
mine AS (
    SELECT r.release_id, r.title_id, r.title AS charted_title, r.label, r.distributor, r.first_weekend,
           r.is_rerelease, l.value
    FROM releases AS r
    JOIN studios AS s ON s.distributor = r.distributor
    JOIN latest AS l USING (release_id)
    WHERE s.studio_id = CAST($1 AS VARCHAR) AND l.value IS NOT NULL
)
SELECT RANK() OVER (ORDER BY m.value DESC) AS rank, m.release_id, m.title_id,
       coalesce(t.title, m.charted_title) AS title, t.year, m.label, m.distributor, m.first_weekend,
       m.is_rerelease, m.value, count(*) OVER () AS matching
FROM mine AS m
LEFT JOIN titles AS t USING (title_id)
ORDER BY rank, m.first_weekend, m.release_id
LIMIT CAST($4 AS BIGINT) OFFSET CAST($5 AS BIGINT)
