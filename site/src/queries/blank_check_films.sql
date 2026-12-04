-- blank_check_films()
--
-- Every episode on the Blank Check wiki's list of films covered (blank_check.parquet), with the
-- film it was matched to, that film's opening weekend and its latest total.
--
-- One row per row of the wiki's list: a film covered twice (main feed and Patreon) has two.
-- title_id is NULL where no film matched (TV, shorts, films from before our charts). The
-- opening weekend is the first chart of the film's earliest original run (not a re-release),
-- if that chart ended within 10 days of the film's release date: a film that was already
-- playing when our charts start in January 1982 has none, and so has no game. opening_rank and
-- opening_gross are the film's place and gross that weekend. cume_nominal is its latest total.
-- episode_share is the episode's number over its feed's highest (1 is the feed's newest), so
-- the newest episodes of both feeds can be listed first together.
WITH opening AS (
    SELECT o.title_id, o.w AS opening_weekend
    FROM (
        SELECT r.title_id, min(r.first_weekend) AS w
        FROM releases AS r
        WHERE NOT coalesce(r.is_rerelease, false) AND r.title_id IS NOT NULL
        GROUP BY r.title_id
    ) AS o
    JOIN titles AS t USING (title_id)
    WHERE t.release_date IS NULL OR o.w <= t.release_date + INTERVAL 10 DAY
),
opening_row AS (
    SELECT o.title_id, o.opening_weekend, min(s.rank) AS opening_rank, max(s.weekend_gross) AS opening_gross
    FROM opening AS o
    JOIN snapshots AS s ON s.title_id = o.title_id AND s.weekend_end = o.opening_weekend
    GROUP BY o.title_id, o.opening_weekend
),
cume AS (
    SELECT title_id, arg_max_null(cume_nominal, as_of) AS cume_nominal
    FROM title_cume
    GROUP BY title_id
)
SELECT b.wiki_title, b.note, b.year AS wiki_year, b.episode, b.episode_no, b.feed, b.series, b.page,
       b.title_id, t.title, t.year, o.opening_weekend, o.opening_rank, o.opening_gross, c.cume_nominal,
       CAST(b.episode_no AS DOUBLE) / max(b.episode_no) OVER (PARTITION BY b.feed) AS episode_share
FROM blank_check AS b
LEFT JOIN titles AS t USING (title_id)
LEFT JOIN opening_row AS o USING (title_id)
LEFT JOIN cume AS c USING (title_id)
ORDER BY b.feed, b.episode_no, b.wiki_title
