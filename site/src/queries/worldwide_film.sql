-- A film's worldwide grosses (worldwide table): its row on Box Office Mojo's lifetime worldwide
-- chart (every run counted) first, if it's there, then each yearly worldwide chart it's on (its
-- first run, and any re-release that charted), oldest first.
-- $1 title_id
SELECT chart, chart_year, title, worldwide, domestic, international, is_rounded, captured, capture_url
FROM worldwide
WHERE title_id = $1
ORDER BY chart = 'year', chart_year, rank;
