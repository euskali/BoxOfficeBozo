-- checks_summary()
--
-- One row of counts for the Data checks page (/about/checks): what the weekend charts cover, and
-- how many of each known problem the data has. checks_missing_weekends, checks_totals_backward
-- and checks_unmatched list them.
--   first_weekend, latest_weekend   the first and the latest chart
--   weekends            charts (distinct weekend_end dates)
--   missing_weekends    Sundays from the first chart to the latest with no chart. A chart that
--                       ends on a holiday Monday counts for the Sunday before it, as in checks.py.
--   estimate_weekends   charts with at least one Sunday estimate (is_estimate)
--   backward_rows       times a release's running total is lower than on its previous chart
--   backward_releases   releases that happened to
--   unmatched_releases  releases not matched to a Wikidata film (match_method 'unmatched')
--   unmatched_gross     those releases' latest running totals, added up
--   all_gross           every release's latest running total, added up
WITH sundays AS (
    SELECT DISTINCT CAST(weekend_end - CAST(dayofweek(weekend_end) AS INTEGER) AS DATE) AS sunday
    FROM snapshots
),
coverage AS (
    SELECT min(weekend_end) AS first_weekend, max(weekend_end) AS latest_weekend,
           count(DISTINCT weekend_end) AS weekends,
           count(DISTINCT CASE WHEN is_estimate THEN weekend_end END) AS estimate_weekends
    FROM snapshots
),
missing AS (
    SELECT coalesce(date_diff('day', min(sunday), max(sunday)) // 7 + 1 - count(*), 0) AS missing_weekends
    FROM sundays
),
steps AS (
    SELECT release_id, total_gross,
           lag(total_gross) OVER (PARTITION BY release_id ORDER BY weekend_end) AS prev_total
    FROM snapshots
    WHERE total_gross IS NOT NULL
),
backward AS (
    SELECT count(*) AS backward_rows, count(DISTINCT release_id) AS backward_releases
    FROM steps
    WHERE total_gross < prev_total
),
latest AS (
    SELECT release_id, arg_max(total_gross, weekend_end) AS gross
    FROM snapshots
    WHERE total_gross IS NOT NULL
    GROUP BY release_id
),
matching AS (
    SELECT count(*) FILTER (WHERE r.match_method = 'unmatched') AS unmatched_releases,
           CAST(coalesce(sum(l.gross) FILTER (WHERE r.match_method = 'unmatched'), 0) AS BIGINT) AS unmatched_gross,
           CAST(coalesce(sum(l.gross), 0) AS BIGINT) AS all_gross
    FROM releases AS r
    LEFT JOIN latest AS l USING (release_id)
)
SELECT c.first_weekend, c.latest_weekend, c.weekends, m.missing_weekends, c.estimate_weekends,
       b.backward_rows, b.backward_releases, u.unmatched_releases, u.unmatched_gross, u.all_gross
FROM coverage AS c, missing AS m, backward AS b, matching AS u
