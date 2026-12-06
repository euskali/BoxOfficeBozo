-- trade_lists()
--
-- The trade papers' all-time lists we've typed in (trade_lists.parquet, from
-- data/manual/trade_alltime_lists.csv), newest first: one row per list, with how many films it
-- has, how many of them have a page on the site, its smallest figure, whether every figure on it
-- is a rental, and whether it is typed in whole (else only its top: the first ten and any tied
-- with the tenth).
SELECT l.publication, l.list_date, l.list_title, count(*) AS films, count(t.title_id) AS on_site,
       min(l.amount_usd) AS smallest, bool_and(l.is_rental) AS all_rentals,
       bool_and(l.whole_list) AS whole_list
FROM trade_lists AS l
LEFT JOIN titles AS t ON t.title_id = l.title_id
GROUP BY l.publication, l.list_date, l.list_title
ORDER BY l.list_date DESC, l.publication, l.list_title
