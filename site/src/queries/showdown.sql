-- showdown(title_ids, measure)
--
-- Several films' running totals, week by week from their first weekend chart, to set side by
-- side: each title's title_cume rows (one for each weekend its total changed), week 1 its first.
--   $1 title_ids  comma-separated, in the order to show them
--   $2 measure    'nominal' | 'cpi' | 'admissions'
--
-- pick is the title's place in $1; ids with no rows are left out. week counts calendar weeks,
-- so a re-release comes years later. A title whose first row is a pre-1982 baseline
-- (baseline = true) counts its weeks from 1982-01-01. as_of is the date of the chart the total
-- is from: the page's "by date" view lines the films up on it. cume_cpi is in 1982-84 dollars
-- (cpi_factor.sql converts).
WITH ids AS (
    SELECT string_split(CAST($1 AS VARCHAR), ',') AS ids
)
SELECT list_position(ids.ids, c.title_id) AS pick, c.title_id, t.title, t.year, c.as_of,
       date_diff('day', min(c.as_of) OVER (PARTITION BY c.title_id), c.as_of) // 7 + 1 AS week,
       CASE CAST($2 AS VARCHAR)
           WHEN 'nominal' THEN CAST(c.cume_nominal AS DOUBLE)
           WHEN 'cpi' THEN c.cume_cpi
           WHEN 'admissions' THEN c.cume_admissions
           ELSE error('unknown measure: ' || CAST($2 AS VARCHAR))
       END AS value,
       c.baseline, t.baseline_is_rental
FROM title_cume AS c
JOIN titles AS t USING (title_id)
CROSS JOIN ids
WHERE list_contains(ids.ids, c.title_id)
ORDER BY pick, c.as_of
