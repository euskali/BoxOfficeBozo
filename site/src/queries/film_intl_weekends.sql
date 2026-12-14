-- film_intl_weekends(title_id)
--
-- A film's overseas run, weekend by weekend, every release of it that has one, oldest first.
--   $1 title_id
--
-- From the old Box Office Mojo site's overseas weekend pages, archived (intl_weekends.parquet:
-- films that opened before the site moved in 2019, the biggest of them mostly). to_date is the
-- overseas gross to date as the page gave it: it can go down when a market's figure was revised.
-- lw_gross is the same release's gross the overseas weekend before (NULL when it has none then).
-- label is the release's label (NULL for the original release); capture_url the page as archived.
WITH mine AS (
    SELECT w.*, r.label
    FROM intl_weekends AS w
    JOIN releases AS r USING (release_id)
    WHERE r.title_id = CAST($1 AS VARCHAR)
)
SELECT m.weekend_start, m.weekend_end, m.release_id, m.label, m.week, m.rank, m.weekend_gross,
       p.weekend_gross AS lw_gross, m.territories, m.to_date, m.capture_url
FROM mine AS m
LEFT JOIN mine AS p ON p.release_id = m.release_id AND p.weekend_start = m.weekend_start - 7
ORDER BY m.weekend_start, m.release_id
