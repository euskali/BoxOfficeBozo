-- film_weekly_ones(title_id)
--
-- The weeks a film was #1 in the trade papers' weekly surveys before 1982 (weekly_ones.parquet),
-- oldest first, with the paper, the headline and the source.
--   $1 title_id   VARCHAR
SELECT publication, issue_date, chart_title, title, company, headline, page, source, source_url, notes
FROM weekly_ones
WHERE title_id = $1
ORDER BY issue_date, publication
