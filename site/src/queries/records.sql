-- records(as_of, measure, chart, opt, mpaa, month, season, limit, offset, title_id)
--
-- One record chart as it stood on a date: the entries of record_entries (record_entries.sql)
-- that count on that date, ranked.
--   $1 as_of     DATE ('YYYY-MM-DD')
--   $2 measure   'nominal' | 'cpi' | 'admissions' (only the money charts change with it)
--   $3 chart     record_entries.chart
--   $4 opt       record_entries.opt, or NULL for a chart without options
--   $5 mpaa      only films with this rating (NULL: any)
--   $6 month     only releases that opened in this month, 1 to 12 (NULL: any)
--   $7 season    only releases that opened in this season (NULL: any)
--   $8 limit     $9 offset: paging
--   $10 title_id only this film's entries (NULL: every film), for its place on the chart
--
-- rank is 1 + the number of entries with a better figure (higher first, or lower for dir = -1),
-- so ties share a rank, then go by date. matching counts the chart's entries on that date. An
-- entry with no figure in the measure (a gross that couldn't be priced) is left out, as the
-- leaderboard leaves out a film with no value. value is in the measure's units: dollars, CPI
-- dollars of 1982-84 (cpi_factor.sql converts), tickets, theaters, weekends, or a fraction.
-- unrated: with a rating asked for, how many of the chart's entries on that date (the other
-- filters applied) are for films we have no rating for (rating_known), so can't be placed; 0
-- otherwise.
WITH dated AS (
    SELECT e.*,
           CASE CAST($2 AS VARCHAR)
               WHEN 'nominal' THEN e.v_nominal
               WHEN 'cpi' THEN e.v_cpi
               WHEN 'admissions' THEN e.v_admissions
               ELSE error('unknown measure: ' || CAST($2 AS VARCHAR))
           END AS value
    FROM record_entries AS e
    WHERE e.chart = CAST($3 AS VARCHAR)
      AND e.opt IS NOT DISTINCT FROM CAST($4 AS VARCHAR)
      AND e.day <= CAST($1 AS DATE) AND e.until > CAST($1 AS DATE)
      AND (CAST($6 AS INTEGER) IS NULL OR e.month = CAST($6 AS INTEGER))
      AND (CAST($7 AS VARCHAR) IS NULL OR e.season = CAST($7 AS VARCHAR))
),
valid AS (
    SELECT *
    FROM dated
    WHERE value IS NOT NULL AND (CAST($5 AS VARCHAR) IS NULL OR mpaa = CAST($5 AS VARCHAR))
),
unrated AS (
    SELECT CASE WHEN CAST($5 AS VARCHAR) IS NULL THEN 0
                ELSE count(*) FILTER (WHERE NOT rating_known AND value IS NOT NULL) END AS unrated
    FROM dated
),
ranked AS (
    SELECT *, RANK() OVER (ORDER BY value * dir DESC) AS rank, count(*) OVER () AS matching
    FROM valid
)
SELECT r.rank, r.matching, r.release_id, r.title_id, t.title, t.year, rel.label,
       rel.title AS release_title, coalesce(rel.is_rerelease, false) AS is_rerelease, r.value, r.money,
       r.weekend_end, r.weeks, r.weekend_gross, r.theaters, r.total_gross, r.long_weekend,
       r.is_estimate, r.mpaa, r.month, r.season, u.unrated
FROM ranked AS r
CROSS JOIN unrated AS u
JOIN titles AS t USING (title_id)
LEFT JOIN releases AS rel USING (release_id)
WHERE CAST($10 AS VARCHAR) IS NULL OR r.title_id = CAST($10 AS VARCHAR)
ORDER BY r.rank, r.weekend_end, r.release_id
LIMIT CAST($8 AS BIGINT) OFFSET CAST($9 AS BIGINT)
