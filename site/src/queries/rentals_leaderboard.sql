-- rentals_leaderboard(as_of, limit, offset, from_year, to_year, title_id, compare_to)
--
-- The all-time list before our weekend charts (1982): every film on the trade papers' all-time
-- lists of film rentals (trade_lists.parquet), ranked by its figure on a date. Rentals are the
-- distributors' share of the box office, not gross, so this list is never mixed with
-- leaderboard.sql's.
--   $1 as_of      DATE ('YYYY-MM-DD'): the date to rank on
--   $2 limit      $3 offset: paging over the rows that pass the filters
--   $4 from_year  $5 to_year: only films of these years (NULL: no bound)
--   $6 title_id   only this film (NULL: every film), for a film's rank on a date
--   $7 compare_to DATE or NULL: an earlier date to compare with. prev_rank is the film's rank
--                 on that date among the films passing the year filters (the title filter
--                 aside); NULL when it had no figure then, and always NULL with compare_to NULL.
--
-- A film keeps the figure of the latest list on or before the date that gives one (it may have
-- dropped below the part of a list that's typed in), so its total steps up on the date of the
-- first list that shows a re-issue's money, and down when a list prints a lower figure. A film
-- is the same film from list to list by film_key. list_date, publication and list_title say
-- which list its figure is from; list_rank is its rank there (NULL for a film typed in from
-- below the top). title_id, title and year are its page's here when it has one, else as last
-- printed, leaving out the printings data/manual/trade_list_titles.csv links to another way the
-- lists print the film (match_method 'same_as': the 1980 list's "Airport (1979)" is Airport 1975)
-- unless it has no other. all_time_rank ranks every film with a figure on the date; rank ranks the rows that
-- pass the filters, and matching counts them. Ties share a rank, then sort by title.
WITH listed AS (
    SELECT film_key, list_date, amount_usd, title, year, title_id, rank, publication, list_title, match_method
    FROM trade_lists
    WHERE is_rental AND amount_usd IS NOT NULL AND film_key IS NOT NULL
    -- A film printed twice on one list (Variety's 1980 list has Annie Hall at $18,093,000 and
    -- again at $12,000,000) counts once there, with the bigger figure.
    QUALIFY row_number() OVER (PARTITION BY film_key, publication, list_date, list_title
                               ORDER BY amount_usd DESC, rank NULLS LAST) = 1
),
latest AS (
    SELECT film_key, max(list_date) AS list_date,
           arg_max_null(amount_usd, list_date) AS amount_usd,
           CASE WHEN count(*) FILTER (WHERE match_method IS DISTINCT FROM 'same_as') > 0
                THEN arg_max_null(title, list_date) FILTER (WHERE match_method IS DISTINCT FROM 'same_as')
                ELSE arg_max_null(title, list_date) END AS printed_title,
           CASE WHEN count(*) FILTER (WHERE match_method IS DISTINCT FROM 'same_as') > 0
                THEN arg_max_null(year, list_date) FILTER (WHERE match_method IS DISTINCT FROM 'same_as')
                ELSE arg_max_null(year, list_date) END AS printed_year,
           arg_max_null(rank, list_date) AS list_rank,
           arg_max_null(publication, list_date) AS publication,
           arg_max_null(list_title, list_date) AS list_title,
           max(title_id) AS matched_id
    FROM listed
    WHERE list_date <= CAST($1 AS DATE)
    GROUP BY film_key
),
films AS (
    SELECT l.*, t.title_id, coalesce(t.title, l.printed_title) AS title,
           coalesce(t.year, l.printed_year) AS year
    FROM latest AS l
    LEFT JOIN titles AS t ON t.title_id = l.matched_id
),
ranked AS (
    SELECT *, RANK() OVER (ORDER BY amount_usd DESC) AS all_time_rank
    FROM films
),
filtered AS (
    SELECT *
    FROM ranked
    WHERE (CAST($4 AS INTEGER) IS NULL OR year >= CAST($4 AS INTEGER))
      AND (CAST($5 AS INTEGER) IS NULL OR year <= CAST($5 AS INTEGER))
      AND (CAST($6 AS VARCHAR) IS NULL OR matched_id = CAST($6 AS VARCHAR))
),
previous AS (
    SELECT p.film_key, RANK() OVER (ORDER BY p.amount_usd DESC) AS prev_rank
    FROM (
        SELECT film_key, arg_max_null(amount_usd, list_date) AS amount_usd,
               CASE WHEN count(*) FILTER (WHERE match_method IS DISTINCT FROM 'same_as') > 0
                    THEN arg_max_null(year, list_date) FILTER (WHERE match_method IS DISTINCT FROM 'same_as')
                    ELSE arg_max_null(year, list_date) END AS printed_year,
               max(title_id) AS matched_id
        FROM listed
        WHERE CAST($7 AS DATE) IS NOT NULL AND list_date <= CAST($7 AS DATE)
        GROUP BY film_key
    ) AS p
    LEFT JOIN titles AS t ON t.title_id = p.matched_id
    WHERE (CAST($4 AS INTEGER) IS NULL OR coalesce(t.year, p.printed_year) >= CAST($4 AS INTEGER))
      AND (CAST($5 AS INTEGER) IS NULL OR coalesce(t.year, p.printed_year) <= CAST($5 AS INTEGER))
)
SELECT RANK() OVER (ORDER BY f.amount_usd DESC) AS rank, f.all_time_rank, p.prev_rank, f.film_key,
       f.title_id, f.title, f.year, f.amount_usd, f.list_date, f.publication, f.list_title, f.list_rank,
       count(*) OVER () AS matching
FROM filtered AS f
LEFT JOIN previous AS p USING (film_key)
ORDER BY rank, f.title, f.film_key
LIMIT CAST($2 AS BIGINT) OFFSET CAST($3 AS BIGINT)
