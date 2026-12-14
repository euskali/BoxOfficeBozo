-- weekly_ones_years()
--
-- The years of weekly #1s we have (weekly_ones.parquet), oldest first: how many issues, how many
-- different films were #1 in them, and how many issues named no #1.
SELECT CAST(year(issue_date) AS INTEGER) AS year, count(*) AS issues,
       count(DISTINCT film_key) AS films, count(*) - count(title) AS no_number_one
FROM weekly_ones
GROUP BY 1
ORDER BY 1
