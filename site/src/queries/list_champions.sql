-- list_champions()
--
-- The all-time #1 before the weekend charts, from the trade papers' all-time lists
-- (trade_lists.parquet): the top film of each list, oldest first, with the lists one film topped
-- in a row numbered as one run. A film is the same film from list to list when it's matched to
-- the same Wikidata film (or the same page here), else when the printed title is the same give
-- or take case and a leading "the", "a" or "an" ("Sound of Music", "The Sound of Music").
--
-- title, year and amount_usd are as printed on that list (amount_usd is rentals when
-- is_rental, and NULL when the list gives no single figure). title_id is the film's page here,
-- if it has one, with film_title and film_year its title and year there. passed is the #1 of
-- the list before, on the first list of a run (NULL otherwise, and on the first list): its
-- title on its page here, passed_id, or as printed when it has none.
WITH tops AS (
    SELECT l.publication, l.list_date, l.list_title, l.title, l.year, l.amount_usd, l.is_rental,
           l.title_id AS matched_id,
           coalesce(l.wikidata_qid, l.title_id,
                    regexp_replace(lower(trim(l.title)), '^(the|a|an) +', '')) AS film
    FROM trade_lists AS l
    WHERE l.rank = 1
),
marked AS (
    SELECT *,
           lag(film) OVER w AS film_before,
           lag(title) OVER w AS title_before,
           lag(matched_id) OVER w AS id_before
    FROM tops
    WINDOW w AS (PARTITION BY publication ORDER BY list_date)
),
runs AS (
    SELECT *,
           CAST(sum(CASE WHEN film_before IS NULL OR film_before <> film THEN 1 ELSE 0 END)
               OVER (PARTITION BY publication ORDER BY list_date ROWS UNBOUNDED PRECEDING) AS INTEGER) AS run,
           film_before IS NOT NULL AND film_before <> film AS new_run
    FROM marked
)
SELECT r.publication, r.list_date, r.list_title, r.run, r.title, r.year, r.amount_usd, r.is_rental,
       t.title_id, t.title AS film_title, t.year AS film_year,
       CASE WHEN r.new_run THEN coalesce(p.title, r.title_before) END AS passed,
       CASE WHEN r.new_run THEN p.title_id END AS passed_id
FROM runs AS r
LEFT JOIN titles AS t ON t.title_id = r.matched_id
LEFT JOIN titles AS p ON p.title_id = r.id_before
ORDER BY r.list_date, r.publication
