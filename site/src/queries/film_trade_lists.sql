-- film_trade_lists(title_id)
--
-- The trade papers' all-time lists a film is on, oldest first: the list, the film's rank and
-- figure on it (rentals when is_rental; rank is NULL when the film is typed in from below the
-- list's top), the title as printed, how many films the list has ranked here, and whether that
-- is the whole list (else only its top).
--
-- $1 title_id.
SELECT l.publication, l.list_date, l.list_title, l.rank, l.title, l.amount_usd, l.is_rental, n.films,
       n.whole_list
FROM trade_lists AS l
JOIN (
    SELECT publication, list_date, list_title, count(rank) AS films, bool_and(whole_list) AS whole_list
    FROM trade_lists
    GROUP BY publication, list_date, list_title
) AS n USING (publication, list_date, list_title)
WHERE l.title_id = $1
ORDER BY l.list_date, l.publication, l.list_title
