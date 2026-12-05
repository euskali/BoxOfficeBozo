-- film_trade_lists(title_id)
--
-- The trade papers' all-time lists a film is on, oldest first: the list, the film's rank and
-- figure on it (rentals when is_rental), the title as printed, and how many films the list has.
--
-- $1 title_id.
SELECT l.publication, l.list_date, l.list_title, l.rank, l.title, l.amount_usd, l.is_rental, n.films
FROM trade_lists AS l
JOIN (
    SELECT publication, list_date, list_title, count(*) AS films
    FROM trade_lists
    GROUP BY publication, list_date, list_title
) AS n USING (publication, list_date, list_title)
WHERE l.title_id = $1
ORDER BY l.list_date, l.publication, l.list_title
