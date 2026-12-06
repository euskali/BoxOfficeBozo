-- game(title_id, on_date, top_n)
--
-- The Box Office Game for a film: the top of the chart for its opening weekend, with hints for
-- every film on it.
--   $1 title_id   the film the game is for, or NULL for any weekend's game (then $2 is needed)
--   $2 on_date    DATE ('YYYY-MM-DD') or NULL. NULL plays the film's opening weekend, as
--                 blank_check_films.sql finds it; a date plays the weekend ending on or before it
--   $3 top_n      how many places the game names (10)
--
-- Rows: places 1 to top_n of that chart, then the film itself if it placed lower (is_film marks
-- its row wherever it is). No rows when the film has no opening weekend in our charts and no
-- date is given. opening_weekend is the film's opening weekend (NULL if it has none), and
-- prev_weekend_end / next_weekend_end the charts either side of this one, for paging.
-- last_rank and last_weekend_gross are each release's rank and weekend gross on the chart
-- before, when that chart ended within 10 days (as in weekend_chart.sql), else NULL.
--
-- The hints: starring lists the top 4 billed actors' names in billing order, directors the
-- film's directors' names, and starring_ids / director_ids their person_ids in the same order, for
-- links. distributor is the release's (spelled out: Buena Vista for the old charts' BV), genres Box
-- Office Mojo's (from the 1982-2016 charts) else TMDB's, and studios, tagline, other_taglines and
-- overview come from TMDB (film_info.parquet). title is the film's (titles.parquet); charted_title
-- the release's title as the chart printed it.
WITH opening AS (
    SELECT o.w
    FROM (
        SELECT min(r.first_weekend) AS w
        FROM releases AS r
        WHERE r.title_id = CAST($1 AS VARCHAR) AND NOT coalesce(r.is_rerelease, false)
    ) AS o
    JOIN titles AS t ON t.title_id = CAST($1 AS VARCHAR)
    WHERE o.w IS NOT NULL AND (t.release_date IS NULL OR o.w <= t.release_date + INTERVAL 10 DAY)
),
chosen AS (
    SELECT max(s.weekend_end) AS w
    FROM snapshots AS s
    WHERE s.weekend_end <= coalesce(CAST($2 AS DATE), (SELECT w FROM opening))
),
previous AS (
    SELECT max(s.weekend_end) AS w FROM snapshots AS s, chosen AS c WHERE s.weekend_end < c.w
),
following AS (
    SELECT min(s.weekend_end) AS w FROM snapshots AS s, chosen AS c WHERE s.weekend_end > c.w
),
last_week AS (
    SELECT s.release_id, min(s.rank) AS rank, max(s.weekend_gross) AS weekend_gross
    FROM snapshots AS s, chosen AS c, previous AS p
    WHERE s.weekend_end = p.w AND p.w >= c.w - INTERVAL 10 DAY
    GROUP BY s.release_id
),
chart AS (
    SELECT s.*
    FROM snapshots AS s
    JOIN chosen AS c ON s.weekend_end = c.w
    WHERE s.rank <= $3 OR s.title_id = CAST($1 AS VARCHAR)
),
starring AS (
    SELECT c.title_id, list(p.name ORDER BY c.billing, p.name, p.person_id) AS starring,
           list(p.person_id ORDER BY c.billing, p.name, p.person_id) AS starring_ids
    FROM credits AS c
    JOIN people AS p USING (person_id)
    WHERE c.role = 'actor' AND c.billing <= 4 AND p.name IS NOT NULL
      AND c.title_id IN (SELECT title_id FROM chart)
    GROUP BY c.title_id
),
directors AS (
    SELECT c.title_id, list(p.name ORDER BY p.name, p.person_id) AS directors,
           list(p.person_id ORDER BY p.name, p.person_id) AS director_ids
    FROM credits AS c
    JOIN people AS p USING (person_id)
    WHERE c.role = 'director' AND p.name IS NOT NULL AND c.title_id IN (SELECT title_id FROM chart)
    GROUP BY c.title_id
)
SELECT s.weekend_end, s.rank, l.rank AS last_rank, s.release_id, s.title_id, t.title,
       r.title AS charted_title, t.year, r.distributor, s.weekend_gross,
       l.weekend_gross AS last_weekend_gross, s.theaters, s.total_gross, s.weeks, s.is_estimate,
       coalesce(t.genres, i.genres) AS genres, i.studios, i.tagline, i.other_taglines, i.overview,
       i.tmdb_id, st.starring, st.starring_ids, d.directors, d.director_ids,
       coalesce(s.title_id = CAST($1 AS VARCHAR), false) AS is_film,
       (SELECT w FROM opening) AS opening_weekend,
       p.w AS prev_weekend_end, f.w AS next_weekend_end
FROM chart AS s
CROSS JOIN previous AS p
CROSS JOIN following AS f
LEFT JOIN last_week AS l USING (release_id)
LEFT JOIN releases AS r USING (release_id)
LEFT JOIN titles AS t ON t.title_id = s.title_id
LEFT JOIN film_info AS i ON i.title_id = s.title_id
LEFT JOIN starring AS st ON st.title_id = s.title_id
LEFT JOIN directors AS d ON d.title_id = s.title_id
ORDER BY s.rank NULLS LAST, s.weekend_gross DESC NULLS LAST, s.release_id
