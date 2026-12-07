-- company(company_id)
--
-- One production company (companies.parquet) and how many films here it's credited on.
--   $1 company_id  a Wikidata QID
SELECT c.company_id, c.name, count(DISTINCT tc.title_id) AS films
FROM companies AS c
LEFT JOIN title_companies AS tc USING (company_id)
WHERE c.company_id = CAST($1 AS VARCHAR)
GROUP BY c.company_id, c.name
