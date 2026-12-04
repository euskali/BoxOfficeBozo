-- checks_missing_weekends()
--
-- The weekends from the first chart to the latest that have no chart, as runs of consecutive
-- Sundays, oldest first. A chart that ends on a holiday Monday counts for the Sunday before it,
-- as in checks.py.
--   first_sunday, last_sunday   the run's first and last missing weekend (equal for a single one)
--   weekends                    how many weekends the run covers
WITH sundays AS (
    SELECT DISTINCT CAST(weekend_end - CAST(dayofweek(weekend_end) AS INTEGER) AS DATE) AS sunday
    FROM snapshots
),
every_sunday AS (
    SELECT CAST(unnest(generate_series(min(sunday), max(sunday), INTERVAL 7 DAY)) AS DATE) AS sunday
    FROM sundays
),
missing AS (
    SELECT e.sunday, row_number() OVER (ORDER BY e.sunday) AS n
    FROM every_sunday AS e
    ANTI JOIN sundays AS s ON s.sunday = e.sunday
)
SELECT min(sunday) AS first_sunday, max(sunday) AS last_sunday, count(*) AS weekends
FROM missing
GROUP BY sunday - CAST(n * 7 AS INTEGER)
ORDER BY first_sunday
