-- weekly_ones(year)
--
-- The trade papers' weekly #1 before the weekend charts (weekly_ones.parquet, from
-- data/manual/weekly_number_ones.csv), for one year, oldest first: one row per issue, with the
-- film's page here (title_id and film_title, only when it has one), and run_week, the film's
-- weeks in a row at #1 counting this one (a week with no #1 breaks a run). A week the paper named
-- no #1 has no title.
--   $1 year   INTEGER
WITH flagged AS (
    SELECT w.*,
           -- 1 where a new run starts: a change of film, or a week with no #1
           CASE WHEN w.film_key IS NOT NULL
                     AND w.film_key IS NOT DISTINCT FROM lag(w.film_key) OVER (PARTITION BY w.publication ORDER BY w.issue_date)
                THEN 0 ELSE 1 END AS starts
    FROM weekly_ones AS w
), numbered AS (
    SELECT f.*, sum(f.starts) OVER (PARTITION BY f.publication ORDER BY f.issue_date) AS run_id
    FROM flagged AS f
)
SELECT n.publication, n.issue_date, n.chart_title, n.title, n.company, n.headline, n.page, n.source,
       n.source_url, n.notes, t.title_id, t.title AS film_title,
       CASE WHEN n.film_key IS NULL THEN NULL
            ELSE row_number() OVER (PARTITION BY n.publication, n.run_id ORDER BY n.issue_date) END AS run_week
FROM numbered AS n
LEFT JOIN titles AS t ON t.title_id = n.title_id
WHERE year(n.issue_date) = CAST($1 AS INTEGER)
ORDER BY n.issue_date, n.publication
