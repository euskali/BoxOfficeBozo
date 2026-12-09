-- film_rental_timeline(title_id)
--
-- A film's all-time rank by film rentals before 1982, as a step series: its rank among every
-- film on the trade papers' lists (rentals_leaderboard.sql's all_time_rank) on each list's date,
-- from the first list it's on, with a row wherever its rank or figure changes. Each row holds
-- until the next; the last until 1982, when the weekend charts take over (film_rank_timeline.sql).
--   $1 title_id
WITH listed AS (
    SELECT film_key, list_date, amount_usd, title_id
    FROM trade_lists
    WHERE is_rental AND amount_usd IS NOT NULL AND film_key IS NOT NULL
    -- A film printed twice on one list (Variety's 1980 list has Annie Hall at $18,093,000 and
    -- again at $12,000,000) counts once there, with the bigger figure.
    QUALIFY row_number() OVER (PARTITION BY film_key, publication, list_date, list_title
                               ORDER BY amount_usd DESC, rank NULLS LAST) = 1
),
me AS (
    SELECT DISTINCT film_key FROM listed WHERE title_id = CAST($1 AS VARCHAR)
),
days AS (
    SELECT DISTINCT list_date AS as_of FROM listed
),
state AS (
    SELECT d.as_of, l.film_key, arg_max_null(l.amount_usd, l.list_date) AS value
    FROM days AS d
    JOIN listed AS l ON l.list_date <= d.as_of
    GROUP BY d.as_of, l.film_key
),
ranked AS (
    SELECT as_of, film_key, value, RANK() OVER (PARTITION BY as_of ORDER BY value DESC) AS rank
    FROM state
),
mine AS (
    SELECT r.as_of, r.rank, r.value
    FROM ranked AS r
    JOIN me USING (film_key)
),
changes AS (
    SELECT *, row_number() OVER (ORDER BY as_of) AS n,
           lag(rank) OVER (ORDER BY as_of) AS prev_rank, lag(value) OVER (ORDER BY as_of) AS prev_value
    FROM mine
)
SELECT as_of, rank, value
FROM changes
WHERE n = 1 OR rank IS DISTINCT FROM prev_rank OR value IS DISTINCT FROM prev_value
ORDER BY as_of
