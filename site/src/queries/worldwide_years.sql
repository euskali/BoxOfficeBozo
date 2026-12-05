-- The years that have a worldwide chart, newest first: how many films each lists, how many we
-- matched to a film, and when it was archived (the old site's charts are rounded to $0.1 million).
SELECT chart_year AS year, count(*) AS films, count(title_id) AS matched, max(captured) AS captured,
       bool_or(is_rounded) AS is_rounded
FROM worldwide
WHERE chart = 'year'
GROUP BY chart_year
ORDER BY chart_year DESC;
