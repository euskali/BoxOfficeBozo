-- blank_check_marks()
--
-- The films Blank Check covered, for marking them across the site in Blank Check mode: one row
-- per matched episode (blank_check.parquet rows with a title_id), in feed and episode order.
-- has_game says whether the film has a Box Office Game: an opening weekend in our charts, found
-- as game.sql and blank_check_films.sql find it (the first chart of its original run, within 10
-- days of its release date).
WITH opening AS (
    SELECT o.title_id
    FROM (
        SELECT r.title_id, min(r.first_weekend) AS w
        FROM releases AS r
        WHERE NOT coalesce(r.is_rerelease, false)
          AND r.title_id IN (SELECT title_id FROM blank_check)
        GROUP BY r.title_id
    ) AS o
    JOIN titles AS t USING (title_id)
    WHERE o.w IS NOT NULL AND (t.release_date IS NULL OR o.w <= t.release_date + INTERVAL 10 DAY)
)
SELECT b.title_id, b.episode, b.episode_no, b.feed, b.series, b.page,
       b.title_id IN (SELECT title_id FROM opening) AS has_game
FROM blank_check AS b
WHERE b.title_id IS NOT NULL
ORDER BY b.title_id, CASE b.feed WHEN 'main' THEN 0 WHEN 'patreon' THEN 1 ELSE 2 END, b.episode_no, b.episode
