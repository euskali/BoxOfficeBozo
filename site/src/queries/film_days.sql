-- film_days(title_id)
--
-- A film's daily grosses, every release of it that has them, oldest first.
--   $1 title_id
--
-- The daily grosses are of releases that opened in 2002 or later and grossed $1 million or more
-- (daily.parquet). yd_gross is the same release's gross the day before and lw_gross seven days
-- before (NULL when it has no figure then). label is the release's label (NULL for the original
-- release); holiday Box Office Mojo's note on the day ("Christmas Day"). source is the page the day
-- was read from ('release_page' from 2017, 'old_daily' before) and capture_url its archived copy.
WITH mine AS (
    SELECT d.*, r.label AS release_label
    FROM daily AS d
    JOIN releases AS r USING (release_id)
    WHERE r.title_id = CAST($1 AS VARCHAR) AND d.gross IS NOT NULL
)
SELECT m.day, m.release_id, m.release_label AS label, m.day_num, m.gross, y.gross AS yd_gross,
       w.gross AS lw_gross, m.theaters, m.to_date, m.is_estimate, m.label AS holiday, m.source,
       m.capture_url
FROM mine AS m
LEFT JOIN mine AS y ON y.release_id = m.release_id AND y.day = m.day - 1
LEFT JOIN mine AS w ON w.release_id = m.release_id AND w.day = m.day - 7
ORDER BY m.day, m.release_id
