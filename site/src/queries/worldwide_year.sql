-- One year's worldwide chart, biggest first: every film on it, linked to our film where it
-- matched one. A film with no domestic gross never opened in the US. total counts the whole list,
-- for paging.
-- $1 year, $2 limit, $3 offset
SELECT rank, title_id, title, year, studio, worldwide, domestic, international, is_rounded, captured,
       capture_url, total
FROM (
    SELECT row_number() OVER (ORDER BY w.worldwide DESC NULLS LAST, w.rank) AS rank,
           w.title_id, w.title, t.year, w.studio, w.worldwide, w.domestic, w.international, w.is_rounded,
           w.captured, w.capture_url, count(*) OVER () AS total
    FROM worldwide AS w
    LEFT JOIN titles AS t ON t.title_id = w.title_id
    WHERE w.chart = 'year' AND w.chart_year = $1
)
ORDER BY rank
LIMIT $2 OFFSET $3;
