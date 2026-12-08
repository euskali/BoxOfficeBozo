-- trade_list(publication, list_date)
--
-- One trade paper's all-time list, by rank, as printed: title, company, year and figure as the
-- paper gave them (rentals when is_rental), and each row's source and notes. Films typed in from
-- below the list's top have no rank and come last, biggest figure first. title_id is the film
-- the row was matched to when that film has a page on the site, else NULL; film_title and
-- film_year are its title and year there.
--
-- $1 publication ('Variety'), $2 list_date ('YYYY-MM-DD').
SELECT l.rank, l.title, l.company, l.year, l.amount_usd, l.is_rental, l.source, l.source_url, l.notes,
       l.list_title, t.title_id, t.title AS film_title, t.year AS film_year
FROM trade_lists AS l
LEFT JOIN titles AS t ON t.title_id = l.title_id
WHERE l.publication = $1 AND l.list_date = CAST($2 AS DATE)
ORDER BY l.rank NULLS LAST, l.amount_usd DESC NULLS LAST, l.title
