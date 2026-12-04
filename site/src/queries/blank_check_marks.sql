-- blank_check_marks()
--
-- The films Blank Check covered, for marking them across the site in Blank Check mode: one row
-- per matched episode (blank_check.parquet rows with a title_id), in feed and episode order.
SELECT title_id, episode, episode_no, feed, series, page
FROM blank_check
WHERE title_id IS NOT NULL
ORDER BY title_id, CASE feed WHEN 'main' THEN 0 WHEN 'patreon' THEN 1 ELSE 2 END, episode_no, episode
