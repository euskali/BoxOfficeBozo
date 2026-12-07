-- company(company_id)
--
-- One production company (companies.parquet) and how many films here it's credited on, then any
-- other companies with the same name (its namesakes, earliest films first).
--   $1 company_id  a Wikidata QID
--
-- first_year and last_year span the company's films here (any date). shared_name: another company
-- has the same name (Wikidata has two "Warner Bros. Pictures"); same_years: one of those has the
-- same span too, so only the ID tells them apart.
WITH known AS (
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
SELECT k.company_id, k.name,
       (SELECT count(DISTINCT tc.title_id) FROM title_companies AS tc WHERE tc.company_id = k.company_id) AS films,
       k.first_year, k.last_year, k.shared_name, k.same_years
FROM told AS k
WHERE k.company_id = CAST($1 AS VARCHAR)
   OR k.name = (SELECT name FROM companies WHERE company_id = CAST($1 AS VARCHAR))
ORDER BY k.company_id <> CAST($1 AS VARCHAR), k.first_year NULLS LAST, k.company_id
