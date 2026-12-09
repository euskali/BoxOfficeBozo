-- film_rental_steps(title_id)
--
-- How a film's all-time total grew before 1982: its figure on the trade papers' all-time lists
-- of film rentals, oldest first, one row for each list that prints a new figure (a re-issue's
-- money, or a correction). list_rank is its rank on that list (NULL when it's typed in from below
-- the list's top); change is the figure minus the one before (NULL on the first); repeats is how
-- many later lists in a row print the same figure, the last of them on same_until (NULL when
-- none does).
--   $1 title_id
WITH mine AS (
    SELECT publication, list_date, list_title, rank, amount_usd
    FROM trade_lists
    WHERE title_id = CAST($1 AS VARCHAR) AND is_rental AND amount_usd IS NOT NULL
    -- A film printed twice on one list (Variety's 1980 list has Annie Hall at $18,093,000 and
    -- again at $12,000,000) counts once there, with the bigger figure.
    QUALIFY row_number() OVER (PARTITION BY publication, list_date, list_title
                               ORDER BY amount_usd DESC, rank NULLS LAST) = 1
),
marked AS (
    SELECT *, lag(amount_usd) OVER (ORDER BY list_date) AS before
    FROM mine
),
stepped AS (
    SELECT *,
           sum(CASE WHEN before IS NULL OR before <> amount_usd THEN 1 ELSE 0 END)
               OVER (ORDER BY list_date ROWS UNBOUNDED PRECEDING) AS step
    FROM marked
)
SELECT min(list_date) AS list_date,
       arg_min(publication, list_date) AS publication,
       arg_min(list_title, list_date) AS list_title,
       arg_min_null(rank, list_date) AS list_rank,
       arg_min(amount_usd, list_date) AS amount_usd,
       arg_min(amount_usd, list_date) - arg_min_null(before, list_date) AS change,
       CAST(count(*) - 1 AS INTEGER) AS repeats,
       CASE WHEN count(*) > 1 THEN max(list_date) END AS same_until
FROM stepped
GROUP BY step
ORDER BY list_date
