-- film_records(title_id, as_of, measure)
--
-- A film's places on the record charts (record_entries.sql) on a date. For each chart and option
-- where one of its releases has an entry that counts on that date: its best entry and that
-- entry's rank on the whole chart, and where the chart splits that way, among films of its rating
-- (opening weekends and days, widest openings, widest releases) and among releases that opened in
-- the same month and season (opening weekends and days).
--   $1 title_id
--   $2 as_of     DATE ('YYYY-MM-DD')
--   $3 measure   'nominal' | 'cpi' | 'admissions'
--
-- split is 'all', 'mpaa', 'month' or 'season', and split_value the film's rating, month ('7') or
-- season. rank is records.sql's rank of the entry (1 + the entries with a better figure), ties
-- how many others share its figure (and so its rank), and entries how many the chart or split
-- has on that date. A film's best entry is its highest
-- figure (lowest for dir = -1), the earliest of equals. Ordered by rank, then chart (and option:
-- milestones by amount, days of the week Friday first).
WITH valid AS (
    SELECT e.*,
           CASE CAST($3 AS VARCHAR)
               WHEN 'nominal' THEN e.v_nominal
               WHEN 'cpi' THEN e.v_cpi
               WHEN 'admissions' THEN e.v_admissions
               ELSE error('unknown measure: ' || CAST($3 AS VARCHAR))
           END AS value
    FROM record_entries AS e
    WHERE e.day <= CAST($2 AS DATE) AND e.until > CAST($2 AS DATE)
),
scored AS (
    SELECT *, value * dir AS score
    FROM valid
    WHERE value IS NOT NULL
),
best AS (
    SELECT *
    FROM scored
    WHERE title_id = CAST($1 AS VARCHAR)
    QUALIFY row_number() OVER (PARTITION BY chart, opt ORDER BY score DESC, weekend_end, release_id) = 1
),
splits AS (
    SELECT row_number() OVER () AS split_id, *
    FROM (
        SELECT b.*, 'all' AS split, CAST(NULL AS VARCHAR) AS split_value FROM best AS b
        UNION ALL
        SELECT b.*, 'mpaa', b.mpaa FROM best AS b
        WHERE b.chart IN ('opening', 'opening_day', 'widest_opening', 'widest') AND b.mpaa IS NOT NULL
        UNION ALL
        SELECT b.*, 'month', CAST(b.month AS VARCHAR) FROM best AS b
        WHERE b.chart IN ('opening', 'opening_day') AND b.month IS NOT NULL
        UNION ALL
        SELECT b.*, 'season', b.season FROM best AS b
        WHERE b.chart IN ('opening', 'opening_day') AND b.season IS NOT NULL
    )
),
counted AS (
    SELECT sp.split_id, count(*) FILTER (WHERE o.score > sp.score) + 1 AS rank,
           count(*) FILTER (WHERE o.score = sp.score) - 1 AS ties, count(*) AS entries
    FROM splits AS sp
    JOIN scored AS o
      ON o.chart = sp.chart AND o.opt IS NOT DISTINCT FROM sp.opt
     AND (sp.split = 'all'
          OR (sp.split = 'mpaa' AND o.mpaa = sp.split_value)
          OR (sp.split = 'month' AND CAST(o.month AS VARCHAR) = sp.split_value)
          OR (sp.split = 'season' AND o.season = sp.split_value))
    GROUP BY sp.split_id
)
SELECT sp.chart, sp.opt, sp.split, sp.split_value, c.rank, c.ties, c.entries, sp.release_id, rel.label,
       coalesce(rel.is_rerelease, false) AS is_rerelease, sp.value, sp.money, sp.weekend_end,
       sp.weeks, sp.weekend_gross, sp.theaters, sp.total_gross, sp.long_weekend, sp.is_estimate
FROM splits AS sp
JOIN counted AS c USING (split_id)
LEFT JOIN releases AS rel USING (release_id)
ORDER BY c.rank, sp.chart, try_cast(sp.opt AS INTEGER),
         list_position(['fri', 'sat', 'sun', 'mon', 'tue', 'wed', 'thu'], sp.opt), sp.split, sp.split_value
