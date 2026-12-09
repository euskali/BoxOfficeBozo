-- day_chart(on_date)
--
-- One day's chart from the daily grosses: every release with a figure that day, biggest first.
--   $1 on_date    DATE ('YYYY-MM-DD'); a day with no figures snaps back to the latest day before
--                 it that has some (a date before the first day snaps forward to the first)
--
-- The daily grosses are of releases that opened in 2002 or later and grossed $1 million or more
-- (daily.parquet), so rank is among those, not every film playing; tied grosses share a rank.
-- last_rank and yd_gross are the release's rank and gross the day before, lw_gross its gross
-- seven days before (NULL when it has no figure then). holiday is Box Office Mojo's note on the
-- day ("Christmas Day") when a release's page gives one. prev_day and next_day are the days with
-- figures either side (NULL at the ends); first_day and last_day the whole range. title is the
-- film's (titles.parquet); charted_title the release's own; studio_id the studio its distributor
-- counts toward (studios.parquet), for its link. source is the page the day was read from:
-- 'release_page' (Box Office Mojo's release page, 2017 on) or 'old_daily' (the old site's Daily tab).
WITH figures AS (
    SELECT * FROM daily WHERE gross IS NOT NULL
),
bounds AS (
    SELECT min(day) AS first_day, max(day) AS last_day FROM figures
),
chosen AS (
    SELECT coalesce(max(f.day), any_value(b.first_day)) AS d
    FROM bounds AS b
    LEFT JOIN figures AS f ON f.day <= CAST($1 AS DATE)
),
previous AS (
    SELECT max(f.day) AS d FROM figures AS f, chosen AS c WHERE f.day < c.d
),
following AS (
    SELECT min(f.day) AS d FROM figures AS f, chosen AS c WHERE f.day > c.d
),
-- The chosen day, the day before and the same day a week before, each ranked by gross.
near AS (
    SELECT f.release_id, f.day, f.day_num, f.gross, f.theaters, f.to_date, f.is_estimate, f.label,
           f.source, rank() OVER (PARTITION BY f.day ORDER BY f.gross DESC) AS rank
    FROM figures AS f, chosen AS c
    WHERE f.day IN (c.d, c.d - 1, c.d - 7)
),
today AS (
    SELECT n.* FROM near AS n, chosen AS c WHERE n.day = c.d
),
holiday AS (
    SELECT mode(label) AS holiday FROM today WHERE label IS NOT NULL
)
SELECT d.day, d.rank, y.rank AS last_rank, d.release_id, r.title_id, t.title, r.title AS charted_title,
       r.label, r.distributor, st.studio_id, d.gross, y.gross AS yd_gross, w.gross AS lw_gross,
       d.theaters, d.to_date, d.day_num, d.is_estimate, d.source, h.holiday,
       p.d AS prev_day, fo.d AS next_day, b.first_day, b.last_day
FROM today AS d
CROSS JOIN previous AS p
CROSS JOIN following AS fo
CROSS JOIN bounds AS b
CROSS JOIN holiday AS h
LEFT JOIN near AS y ON y.release_id = d.release_id AND y.day = d.day - 1
LEFT JOIN near AS w ON w.release_id = d.release_id AND w.day = d.day - 7
LEFT JOIN releases AS r ON r.release_id = d.release_id
LEFT JOIN studios AS st ON st.distributor = r.distributor
LEFT JOIN titles AS t ON t.title_id = r.title_id
ORDER BY d.rank, d.release_id
