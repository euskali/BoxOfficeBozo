-- film_companies(title_id)
--
-- A film's production companies (title_companies.parquet), with names, alphabetically: Wikidata's
-- statements come here without an order.
--   $1 title_id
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
SELECT DISTINCT tc.company_id, c.name, c.first_year, c.last_year, c.shared_name, c.same_years
FROM title_companies AS tc
LEFT JOIN told AS c USING (company_id)
WHERE tc.title_id = CAST($1 AS VARCHAR)
ORDER BY c.name NULLS LAST, tc.company_id
