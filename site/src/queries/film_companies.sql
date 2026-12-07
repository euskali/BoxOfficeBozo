-- film_companies(title_id)
--
-- A film's production companies (title_companies.parquet), with names, alphabetically: Wikidata's
-- statements come here without an order.
--   $1 title_id
SELECT tc.company_id, c.name
FROM title_companies AS tc
LEFT JOIN companies AS c USING (company_id)
WHERE tc.title_id = CAST($1 AS VARCHAR)
GROUP BY tc.company_id, c.name
ORDER BY c.name NULLS LAST, tc.company_id
