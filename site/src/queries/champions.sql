-- champions(measure, from_year, to_year)
--
-- Every film that was #1 all time by one measure, and when it took over: the top row of
-- leaderboard.sql (each title's latest total on or before a date, the highest first, ties by
-- title_id) on each date a total changed, with the dates one film stayed on top run together.
--   $1 measure    'nominal' | 'cpi' | 'admissions'
--   $2 from_year  $3 to_year: only titles released in these years (NULL: no bound)
--
-- took_over is the first date the film was #1; until is the date the next one took over (NULL
-- while it's still #1, or the date no title had a value, as when a CPI month is missing). value
-- is its total the day it took over, and passed the film it passed (NULL for the first).
-- cume_cpi is in 1982-84 dollars (cpi_factor.sql converts).
--
-- Not every date is ranked in full. A charted total can go down (checks.py lists the drops),
-- but never by more than `slack` below the title's own highest so far (a missing value counts
-- as a drop to 0). So on any date the #1 is at least the highest total seen so far less slack,
-- and a row that was further below the record on its own date can never be #1.
WITH v AS (
    SELECT c.title_id, c.as_of, c.baseline,
           CASE CAST($1 AS VARCHAR)
               WHEN 'nominal' THEN CAST(c.cume_nominal AS DOUBLE)
               WHEN 'cpi' THEN c.cume_cpi
               WHEN 'admissions' THEN c.cume_admissions
               ELSE error('unknown measure: ' || CAST($1 AS VARCHAR))
           END AS value
    FROM title_cume AS c
    JOIN titles AS t USING (title_id)
    WHERE (CAST($2 AS INTEGER) IS NULL OR t.year >= CAST($2 AS INTEGER))
      AND (CAST($3 AS INTEGER) IS NULL OR t.year <= CAST($3 AS INTEGER))
),
spans AS (
    SELECT title_id, as_of, baseline, value,
           coalesce(lead(as_of) OVER (PARTITION BY title_id ORDER BY as_of), DATE '9999-12-31') AS until,
           max(value) OVER (PARTITION BY title_id ORDER BY as_of ROWS UNBOUNDED PRECEDING)
               - coalesce(value, 0) AS fall
    FROM v
),
records AS (
    SELECT as_of AS day, max(max(value)) OVER (ORDER BY as_of ROWS UNBOUNDED PRECEDING) AS record
    FROM v
    GROUP BY as_of
),
near AS (
    SELECT s.*
    FROM spans AS s
    JOIN records AS r ON r.day = s.as_of
    WHERE s.value >= r.record - (SELECT coalesce(max(fall), 0) FROM spans)
),
tops AS (
    SELECT day, title_id, value, baseline
    FROM (
        SELECT r.day, n.title_id, n.value, n.baseline,
               row_number() OVER (PARTITION BY r.day ORDER BY n.value DESC, n.title_id) AS place
        FROM records AS r
        JOIN near AS n ON n.as_of <= r.day AND r.day < n.until
    )
    WHERE place = 1
),
daily AS (
    -- Every date, with its #1 or NULL when no title has a value.
    SELECT r.day, t.title_id, t.value, t.baseline,
           lag(t.title_id) OVER (ORDER BY r.day) AS before,
           row_number() OVER (ORDER BY r.day) AS n
    FROM records AS r
    LEFT JOIN tops AS t USING (day)
),
changes AS (
    SELECT day, title_id, value, baseline, before, lead(day) OVER (ORDER BY day) AS until
    FROM daily
    WHERE n = 1 OR title_id IS DISTINCT FROM before
)
SELECT c.day AS took_over, c.until, c.title_id, t.title, t.year, c.value, c.baseline,
       t.baseline_is_rental, c.before AS passed_id, p.title AS passed
FROM changes AS c
JOIN titles AS t USING (title_id)
LEFT JOIN titles AS p ON p.title_id = c.before
ORDER BY c.day
