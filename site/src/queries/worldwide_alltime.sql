-- Worldwide, all time: each film's worldwide gross from Box Office Mojo's lifetime worldwide
-- chart (every run counted) when it's on it, else the sum of the yearly worldwide charts it's on
-- (its first run and any re-release that charted: basis 'yearly', charts says how many). A film
-- that never opened in the US is here only from the lifetime chart. total counts the list.
-- $1 limit, $2 offset
WITH life AS (
    SELECT title_id, title, chart_year AS year, worldwide, domestic, international, is_rounded, captured,
           'lifetime' AS basis, 1 AS charts
    FROM worldwide
    WHERE chart = 'lifetime'
), yearly AS (
    SELECT title_id, arg_min(title, chart_year) AS title, min(chart_year) AS year,
           sum(worldwide)::BIGINT AS worldwide, sum(domestic)::BIGINT AS domestic,
           sum(international)::BIGINT AS international, bool_or(is_rounded) AS is_rounded,
           max(captured) AS captured, 'yearly' AS basis, count(*)::INTEGER AS charts
    FROM worldwide
    WHERE chart = 'year' AND title_id IS NOT NULL
      AND title_id NOT IN (SELECT title_id FROM life WHERE title_id IS NOT NULL)
    GROUP BY title_id
), films AS (
    SELECT * FROM life
    UNION ALL
    SELECT * FROM yearly
)
SELECT rank, title_id, title, year, worldwide, domestic, international, is_rounded, captured, basis, charts,
       total
FROM (
    SELECT row_number() OVER (ORDER BY f.worldwide DESC NULLS LAST, coalesce(t.title, f.title)) AS rank,
           f.title_id, coalesce(t.title, f.title) AS title, coalesce(t.year, f.year) AS year, f.worldwide,
           f.domestic, f.international, f.is_rounded, f.captured, f.basis, f.charts, count(*) OVER () AS total
    FROM films AS f
    LEFT JOIN titles AS t ON t.title_id = f.title_id
    WHERE f.worldwide IS NOT NULL
)
ORDER BY rank
LIMIT $1 OFFSET $2;
