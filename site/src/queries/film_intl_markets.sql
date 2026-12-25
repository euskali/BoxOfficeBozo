-- film_intl_markets(title_id)
--
-- A film's overseas markets, every release of it that has them: each release's Foreign total
-- first, then its markets, biggest first.
--   $1 title_id
--
-- From the old Box Office Mojo site's Foreign tabs, archived (intl_markets.parquet), or for a film with
-- none, its title page on the new site (page 'title_page': the film's lifetime gross in each market, every
-- release together, on its biggest release's row; as_of is the day the page was archived). country_code
-- '00' is the page's FOREIGN TOTAL row. total is the market's gross as last reported, on as_of, or
-- is_final when the page marked it final. distributor and opening come from the Foreign tab only
-- (page 'foreign_tab'); a release read from its weekend page alone has neither, a title page has no distributor. label is the
-- release's label (NULL for the original release).
SELECT r.first_weekend, m.release_id, r.label, m.country_code, m.country, m.distributor, m.release_date,
       m.opening, m.total, m.as_of, m.is_final, m.page, m.capture_url
FROM intl_markets AS m
JOIN releases AS r USING (release_id)
WHERE r.title_id = CAST($1 AS VARCHAR)
ORDER BY r.first_weekend, m.release_id, m.country_code <> '00', m.total DESC NULLS LAST, m.country
