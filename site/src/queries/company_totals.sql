-- company_totals(as_of, measure, limit, offset, company_id)
--
-- Each production company's total on a date, ranked: what the films it made earned.
--   $1 as_of       DATE ('YYYY-MM-DD')
--   $2 measure     'nominal' | 'cpi' | 'admissions'
--   $3 limit       $4 offset: paging
--   $5 company_id  only this company (NULL: every company). That's its rank and total among
--                  `peers` companies with a total on that date.
--
-- A film counts in full for each of its production companies (title_companies.parquet, from
-- Wikidata's P272), so a co-production counts for every company on it. A company's total is the
-- sum, over its films, of each film's latest total on or before the date (leaderboard.sql's
-- value, found the same way, as person_totals.sql adds up a career). `films` counts those
-- films. Ties share a rank.
--
-- first_year and last_year span the company's films here (any date). shared_name: another company
-- has the same name; same_years: one of those has the same span too, so only the ID tells them apart.
WITH latest AS (
    SELECT title_id,
           CASE CAST($2 AS VARCHAR)
               WHEN 'nominal' THEN CAST(arg_max_null(cume_nominal, as_of) AS DOUBLE)
               WHEN 'cpi' THEN arg_max_null(cume_cpi, as_of)
               WHEN 'admissions' THEN arg_max_null(cume_admissions, as_of)
               ELSE error('unknown measure: ' || CAST($2 AS VARCHAR))
           END AS value
    FROM title_cume
    WHERE as_of <= CAST($1 AS DATE)
    GROUP BY title_id
),
made AS (
    SELECT DISTINCT title_id, company_id FROM title_companies
),
totals AS (
    SELECT m.company_id, sum(l.value) AS value, count(*) AS films
    FROM made AS m
    JOIN latest AS l USING (title_id)
    JOIN titles AS t USING (title_id)
    WHERE l.value IS NOT NULL
    GROUP BY m.company_id
),
ranked AS (
    SELECT *, RANK() OVER (ORDER BY value DESC) AS rank, count(*) OVER () AS peers
    FROM totals
),
-- Companies that share a name (Wikidata has two "Warner Bros. Pictures"), with the years of each
-- one's films here, which tell them apart unless they're the same too.
known AS (
    SELECT c.company_id, c.name, min(t.year) AS first_year, max(t.year) AS last_year
    FROM companies AS c
    LEFT JOIN title_companies AS tc USING (company_id)
    LEFT JOIN titles AS t USING (title_id)
    GROUP BY c.company_id, c.name
),
told AS (
    SELECT *,
           name IS NOT NULL AND count(*) OVER (PARTITION BY name) > 1 AS shared_name,
           name IS NOT NULL AND count(*) OVER (PARTITION BY name, first_year, last_year) > 1 AS same_years
    FROM known
)
SELECT r.rank, r.company_id, c.name, r.value, r.films, r.peers, c.first_year, c.last_year, c.shared_name,
       c.same_years
FROM ranked AS r
LEFT JOIN told AS c USING (company_id)
WHERE CAST($5 AS VARCHAR) IS NULL OR r.company_id = CAST($5 AS VARCHAR)
ORDER BY r.rank, r.company_id
LIMIT CAST($3 AS BIGINT) OFFSET CAST($4 AS BIGINT)
