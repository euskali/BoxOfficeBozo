-- checks_totals_backward()
--
-- Every time a release's running total (total_gross) is lower than on its previous chart,
-- oldest first. The data keeps these as charted; checks.py flags the same rows.
--   weekend_end, total_gross            the chart where the total went down, and that total
--   prev_weekend_end, prev_total        the release's chart before it, and its total there
--   title_id, title                     the film (titles.parquet; the release's title if none)
--   charted_title, label                the release as charted, and its re-release label
--   source, capture_url                 where the lower total came from (capture_url is the
--                                       archived page; NULL for stat695 rows)
WITH steps AS (
    SELECT release_id, title_id, weekend_end, total_gross, source, capture_url,
           lag(total_gross) OVER (PARTITION BY release_id ORDER BY weekend_end) AS prev_total,
           lag(weekend_end) OVER (PARTITION BY release_id ORDER BY weekend_end) AS prev_weekend_end
    FROM snapshots
    WHERE total_gross IS NOT NULL
)
SELECT s.weekend_end, s.release_id, s.title_id, coalesce(t.title, r.title, s.release_id) AS title,
       r.title AS charted_title, r.label, s.prev_weekend_end, s.prev_total, s.total_gross,
       s.prev_total - s.total_gross AS drop, s.source, s.capture_url
FROM steps AS s
LEFT JOIN releases AS r USING (release_id)
LEFT JOIN titles AS t ON t.title_id = s.title_id
WHERE s.total_gross < s.prev_total
ORDER BY s.weekend_end, s.release_id
