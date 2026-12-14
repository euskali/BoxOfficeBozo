-- weekly_ones(year)
--
-- The trade papers' weekly #1 before the weekend charts (weekly_ones.parquet, from
-- data/manual/weekly_number_ones.csv), for one year, oldest first: one row per issue, with the
-- film's page here (title_id and film_title, only when it has one), and run_week, the film's
-- weeks in a row at #1 counting this one (a week with no #1 breaks a run). A week the paper named
-- no #1 has no title.
--   $1 year   INTEGER
WITH numbered AS (
    SELECT w.*,
           -- issues in a row with the same film: a new group starts at each change of film
           sum(CASE WHEN w.film_key IS NOT DISTINCT FROM lag(w.film_key) OVER (PARTITION BY w.publication ORDER BY w.issue_date)
                         AND w.film_key IS NOT NULL THEN 0 ELSE 1 END)
               OVER (PARTITION BY w.publication ORDER BY w.issue_date) AS run_id
    FROM weekly_ones AS w
)
SELECT n.publication, n.issue_date, n.chart_title, n.title, n.company, n.headline, n.page, n.source,
       n.source_url, n.notes, t.title_id, t.title AS film_title,
       CASE WHEN n.film_key IS NULL THEN NULL
            ELSE row_number() OVER (PARTITION BY n.publication, n.run_id ORDER BY n.issue_date) END AS run_week
FROM numbered AS n
LEFT JOIN titles AS t ON t.title_id = n.title_id
WHERE year(n.issue_date) = CAST($1 AS INTEGER)
ORDER BY n.issue_date, n.publication
