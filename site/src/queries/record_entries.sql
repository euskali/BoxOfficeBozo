-- record_entries()
--
-- Builds the record_entries table that records.sql and film_records.sql read: every figure that
-- places a release on one of the record charts, with the date it became known. These are the
-- kinds of chart Box Office Mojo lists on a release's Rankings tab: from the weekend charts, and
-- from the daily grosses (daily: releases that opened in 2002 or later and grossed $1 million or
-- more). Run once after titles, releases, snapshots, daily, cpi and ticket_prices are loaded.
--
-- One row per entry:
--   chart, opt  which chart:
--     'opening'         a release's opening weekend gross (its chart with weeks = 1)
--     'weekend'         its gross in its nth weekend, opt '2' to '12' (the chart with weeks = n)
--     'widest_opening'  theaters on its opening weekend
--     'widest'          the most theaters it has played in so far: a row each time it widens,
--                       each one valid until the next
--     'opening_avg'     opening weekend gross per theater, opening in 600 theaters or more
--     'weekend_avg'     any weekend's gross per theater, in 600 theaters or more that weekend
--                       (a release has a row for each such weekend)
--     'second_drop'     the change from its opening weekend to its second (a fraction, -0.4 for
--                       a 40% drop), opt the least theaters it opened in ('600', '2500', '3000').
--                       Only when the two charts are a week apart and neither is a holiday chart
--                       counted over four days (see long_weekend): those figures don't compare.
--     'fastest', 'slowest'  the weekend number (weeks) of the first chart where the release's
--                       running total had reached opt million dollars ('100' to '900' in steps
--                       of 50); fastest ranks the fewest first. Only when that's the release's
--                       first weekend or an earlier chart of it gives a total (short of the
--                       amount): a release whose charts start partway, already past it (an old
--                       film's original release back for one weekend, or a 1981 film's first
--                       chart in January 1982), doesn't say when it got there
--   From the daily grosses:
--     'opening_day'     a release's first day's gross (day_num 1)
--     'opening_week'    its first seven days' gross, when the daily run has all seven
--     'single_day'      any day's gross, days of $1 million or more (a release has a row for each)
--     'day_of_week'     the same days, by weekday: opt 'fri', 'sat', 'sun', 'mon', 'tue', 'wed', 'thu'
--     'fastest_days'    the day number (day_num) of the first day the release's gross to date
--                       had reached opt million dollars, as 'fastest' counts weekends: only when
--                       that's day 1 or the day before is there and short of it (a run whose days
--                       start partway, already past the amount, doesn't say when it got there)
--   day, until   the entry counts on a date d when day <= d < until (until 9999-12-31: for good).
--                day is the chart's weekend_end, the day the figure is from (a daily figure's
--                own day; an opening week's seventh day).
--   v_nominal, v_cpi, v_admissions   the figure in each measure. The money charts (opening,
--                weekend, opening_avg, weekend_avg) price each weekend's gross as cume.py prices
--                it: CPI dollars of 1982-84 by its month's CPI-U (the latest index for a month
--                after it), admissions by its year's average ticket price; NULL where there's
--                no price. The other charts give the same figure in all three.
--   dir          1 when a higher figure ranks first, -1 when a lower one does (fastest)
--   money        whether the figure is dollars (changes with the measure)
--   mpaa         the film's rating when it's G, PG, PG-13, R or NC-17, else NULL
--   rating_known  false when we have no rating for the film at all (NULL, 'Unknown' or 'Not Yet
--                Rated'); a film listed as Unrated or Not Rated is known to have none
--   month, season  of the release's opening date (its release_date when that falls in its
--                opening weekend's week, else that weekend's Friday). Seasons as Box Office Mojo's
--                season pages define them: winter from the first day after New Year's week or
--                weekend (here: the first Friday after Jan 1, as its "Holiday Season 2014 is
--                November 7-January 1, 2015"), spring from the first Friday in March, summer from
--                the first Friday in May through Labor Day weekend, fall from the day after, and
--                holiday from the first Friday in November into New Year's.
--   weekend_end, weeks, weekend_gross, theaters, total_gross  the chart row the figure is from;
--                for a daily figure its day, day number, gross (an opening week's seven days),
--                theaters and gross to date
--   long_weekend  that chart ends on a Monday or Tuesday: a holiday weekend counted over four
--                days or more (stat695data's holiday charts); its gross isn't a Friday to Sunday one
--   is_estimate  that chart's grosses were Sunday estimates (a day: Box Office Mojo's estimate)
--
-- The theater charts (widest_opening, widest, opening_avg, weekend_avg, second_drop) read a
-- stat695data weekend (1982 to 2016) only once every one of its theater counts is settled.
-- stat695data itself has none of 1,000 or more; those come from the archived chart it was scraped
-- from (snapshots.theaters_capture_url, set too where that chart lists a film with no count). A
-- weekend with a count still missing could leave a wide release out, so it isn't read at all.
CREATE OR REPLACE TABLE record_entries AS
WITH theater_weekends AS (
    SELECT weekend_end, bool_and(theaters IS NOT NULL OR theaters_capture_url IS NOT NULL) AS settled
    FROM snapshots
    WHERE source = 'stat695'
    GROUP BY weekend_end
),
snaps AS (
    SELECT s.release_id, s.title_id, s.weekend_end, s.weekend_gross, s.theaters, s.total_gross,
           s.weeks, coalesce(s.is_estimate, false) AS is_estimate,
           CAST(s.weekend_end - CAST(dayofweek(s.weekend_end) AS INTEGER) AS DATE) AS sunday,
           dayofweek(s.weekend_end) <> 0 AS long_weekend,
           coalesce(s.source, '') <> 'stat695' OR coalesce(tw.settled, false) AS full_theaters,
           coalesce(count(s.total_gross) OVER (PARTITION BY s.release_id ORDER BY s.weekend_end
                                               ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) > 0 AS total_before
    FROM snapshots AS s
    LEFT JOIN theater_weekends AS tw ON tw.weekend_end = s.weekend_end
    WHERE s.release_id IS NOT NULL AND s.title_id IS NOT NULL
),
priced AS (
    SELECT sn.*,
           CAST(sn.weekend_gross AS DOUBLE) AS g_nominal,
           sn.weekend_gross * 100.0 / c.cpi AS g_cpi,
           sn.weekend_gross / tp.avg_price AS g_admissions
    FROM snaps AS sn
    ASOF LEFT JOIN cpi AS c ON CAST(date_trunc('month', sn.weekend_end) AS DATE) >= c.month
    LEFT JOIN ticket_prices AS tp ON tp.year = year(sn.weekend_end)
),
-- A release's chart for each weekend number (a few releases list one number twice: the first counts).
numbered AS (
    SELECT *
    FROM priced
    WHERE weeks IS NOT NULL
    QUALIFY row_number() OVER (PARTITION BY release_id, weeks ORDER BY weekend_end) = 1
),
opening AS (
    SELECT n.*,
           CASE WHEN r.release_date BETWEEN n.sunday - 9 AND n.weekend_end THEN r.release_date
                ELSE CAST(n.sunday - 2 AS DATE) END AS opened
    FROM numbered AS n
    LEFT JOIN releases AS r USING (release_id)
    WHERE n.weeks = 1
),
-- Where each season starts in the year a release opened.
opening_dated AS (
    SELECT o.*,
           make_date(year(opened), 1, 2) + CAST((12 - dayofweek(make_date(year(opened), 1, 2))) % 7 AS INTEGER) AS winter_from,
           make_date(year(opened), 3, 1) + CAST((12 - dayofweek(make_date(year(opened), 3, 1))) % 7 AS INTEGER) AS spring_from,
           make_date(year(opened), 5, 1) + CAST((12 - dayofweek(make_date(year(opened), 5, 1))) % 7 AS INTEGER) AS summer_from,
           make_date(year(opened), 9, 1) + CAST((8 - dayofweek(make_date(year(opened), 9, 1))) % 7 AS INTEGER) AS labor_day,
           make_date(year(opened), 11, 1) + CAST((12 - dayofweek(make_date(year(opened), 11, 1))) % 7 AS INTEGER) AS holiday_from
    FROM opening AS o
),
opening_attrs AS (
    SELECT release_id, month(opened) AS month,
           CASE WHEN opened < winter_from THEN 'holiday'
                WHEN opened < spring_from THEN 'winter'
                WHEN opened < summer_from THEN 'spring'
                WHEN opened <= labor_day THEN 'summer'
                WHEN opened < holiday_from THEN 'fall'
                ELSE 'holiday' END AS season
    FROM opening_dated
),
entries AS (
    -- Opening weekends.
    SELECT 'opening' AS chart, CAST(NULL AS VARCHAR) AS opt, release_id, title_id, weekend_end AS day,
           g_nominal AS v_nominal, g_cpi AS v_cpi, g_admissions AS v_admissions, 1 AS dir, true AS money,
           weekend_end, weeks, weekend_gross, theaters, total_gross, long_weekend, is_estimate
    FROM opening
    WHERE weekend_gross IS NOT NULL
    UNION ALL
    -- The 2nd to 12th weekends.
    SELECT 'weekend', CAST(weeks AS VARCHAR), release_id, title_id, weekend_end,
           g_nominal, g_cpi, g_admissions, 1, true,
           weekend_end, weeks, weekend_gross, theaters, total_gross, long_weekend, is_estimate
    FROM numbered
    WHERE weeks BETWEEN 2 AND 12 AND weekend_gross IS NOT NULL
    UNION ALL
    -- Widest openings.
    SELECT 'widest_opening', NULL, release_id, title_id, weekend_end,
           theaters, theaters, theaters, 1, false,
           weekend_end, weeks, weekend_gross, theaters, total_gross, long_weekend, is_estimate
    FROM opening
    WHERE theaters IS NOT NULL AND full_theaters
    UNION ALL
    -- Opening theater averages, wide openings.
    SELECT 'opening_avg', NULL, release_id, title_id, weekend_end,
           g_nominal / theaters, g_cpi / theaters, g_admissions / theaters, 1, true,
           weekend_end, weeks, weekend_gross, theaters, total_gross, long_weekend, is_estimate
    FROM opening
    WHERE theaters >= 600 AND weekend_gross IS NOT NULL AND full_theaters
    UNION ALL
    -- Weekend theater averages, every weekend in wide release.
    SELECT 'weekend_avg', NULL, release_id, title_id, weekend_end,
           g_nominal / theaters, g_cpi / theaters, g_admissions / theaters, 1, true,
           weekend_end, weeks, weekend_gross, theaters, total_gross, long_weekend, is_estimate
    FROM priced
    WHERE theaters >= 600 AND weekend_gross IS NOT NULL AND full_theaters
),
-- Widest releases: a row each time a release plays in more theaters than ever before.
widening AS (
    SELECT *, max(theaters) OVER (PARTITION BY release_id ORDER BY weekend_end
                                  ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS before
    FROM priced
    WHERE theaters IS NOT NULL AND full_theaters
),
widest AS (
    SELECT 'widest' AS chart, CAST(NULL AS VARCHAR) AS opt, release_id, title_id, weekend_end AS day,
           lead(weekend_end, 1, DATE '9999-12-31') OVER (PARTITION BY release_id ORDER BY weekend_end) AS until,
           CAST(theaters AS DOUBLE) AS v, weekend_end, weeks, weekend_gross, theaters, total_gross,
           long_weekend, is_estimate
    FROM widening
    WHERE before IS NULL OR theaters > before
),
-- Second-weekend drops, by the least theaters each scale opens in.
drops AS (
    SELECT w2.release_id, w2.title_id, w2.weekend_end, w2.weeks, w2.weekend_gross, w2.theaters,
           w2.total_gross, w2.is_estimate OR w1.is_estimate AS is_estimate, w1.theaters AS opened_in,
           (w2.weekend_gross - w1.weekend_gross) / CAST(w1.weekend_gross AS DOUBLE) AS change
    FROM numbered AS w1
    JOIN numbered AS w2 ON w2.release_id = w1.release_id AND w2.weeks = 2
    WHERE w1.weeks = 1 AND w2.sunday = w1.sunday + 7
      AND NOT w1.long_weekend AND NOT w2.long_weekend AND w1.full_theaters AND w2.full_theaters
      AND w1.weekend_gross > 0 AND w2.weekend_gross IS NOT NULL AND w1.theaters IS NOT NULL
),
scales AS (
    SELECT unnest([600, 2500, 3000]) AS least_theaters
),
-- The first chart where each release's running total reached each milestone, when that's its
-- first weekend or an earlier chart shows it short of the amount.
milestones AS (
    SELECT CAST(unnest(generate_series(100000000, 900000000, 50000000)) AS BIGINT) AS amount
),
reached AS (
    SELECT * FROM (
        SELECT m.amount, p.*
        FROM priced AS p
        JOIN milestones AS m ON p.total_gross >= m.amount
        WHERE p.weeks IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY m.amount, p.release_id ORDER BY p.weekend_end) = 1)
    WHERE weeks = 1 OR total_before
),
-- The daily grosses, each day priced as a weekend is: by its month's CPI-U and its year's ticket price.
days AS (
    SELECT d.release_id, r.title_id, d.day, d.day_num, d.gross, d.theaters, d.to_date,
           coalesce(d.is_estimate, false) AS is_estimate,
           CAST(d.gross AS DOUBLE) AS g_nominal, d.gross * 100.0 / c.cpi AS g_cpi, d.gross / tp.avg_price AS g_admissions,
           lag(d.day) OVER w AS prev_day, lag(d.to_date) OVER w AS prev_to_date
    FROM daily AS d
    JOIN releases AS r USING (release_id)
    ASOF LEFT JOIN cpi AS c ON CAST(date_trunc('month', d.day) AS DATE) >= c.month
    LEFT JOIN ticket_prices AS tp ON tp.year = year(d.day)
    WHERE d.gross IS NOT NULL AND r.title_id IS NOT NULL
    WINDOW w AS (PARTITION BY d.release_id ORDER BY d.day)
),
-- Opening weeks: days 1 to 7, all there and in a row.
first_weeks AS (
    SELECT release_id, any_value(title_id) AS title_id, max(day) AS day, sum(gross) AS gross,
           max(to_date) FILTER (WHERE day_num = 7) AS to_date, max(theaters) FILTER (WHERE day_num = 1) AS theaters,
           sum(g_nominal) AS g_nominal, sum(g_cpi) AS g_cpi, sum(g_admissions) AS g_admissions,
           bool_or(is_estimate) AS is_estimate
    FROM days
    WHERE day_num BETWEEN 1 AND 7
    GROUP BY release_id
    HAVING count(DISTINCT day_num) = 7 AND date_diff('day', min(day), max(day)) = 6
),
day_reached AS (
    SELECT * FROM (
        SELECT m.amount, d.*
        FROM days AS d
        JOIN milestones AS m ON d.to_date >= m.amount
        WHERE d.day_num IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY m.amount, d.release_id ORDER BY d.day) = 1)
    WHERE day_num = 1 OR (date_diff('day', prev_day, day) = 1 AND prev_to_date < amount)
),
daily_entries AS (
    SELECT 'opening_day' AS chart, CAST(NULL AS VARCHAR) AS opt, release_id, title_id, day,
           g_nominal AS v_nominal, g_cpi AS v_cpi, g_admissions AS v_admissions, 1 AS dir, true AS money,
           day AS weekend_end, day_num AS weeks, gross AS weekend_gross, theaters, to_date AS total_gross, is_estimate
    FROM days
    WHERE day_num = 1
    UNION ALL
    SELECT 'opening_week', NULL, release_id, title_id, day,
           g_nominal, g_cpi, g_admissions, 1, true,
           day, 7, gross, theaters, to_date, is_estimate
    FROM first_weeks
    UNION ALL
    SELECT 'single_day', NULL, release_id, title_id, day,
           g_nominal, g_cpi, g_admissions, 1, true,
           day, day_num, gross, theaters, to_date, is_estimate
    FROM days
    WHERE gross >= 1000000
    UNION ALL
    SELECT 'day_of_week', lower(strftime(day, '%a')), release_id, title_id, day,
           g_nominal, g_cpi, g_admissions, 1, true,
           day, day_num, gross, theaters, to_date, is_estimate
    FROM days
    WHERE gross >= 1000000
    UNION ALL
    SELECT 'fastest_days', CAST(amount // 1000000 AS VARCHAR), release_id, title_id, day,
           day_num, day_num, day_num, -1, false,
           day, day_num, gross, theaters, to_date, is_estimate
    FROM day_reached
),
all_entries AS (
SELECT e.chart, e.opt, e.release_id, e.title_id, e.day, DATE '9999-12-31' AS until,
       e.v_nominal, e.v_cpi, e.v_admissions, e.dir, e.money,
       e.weekend_end, e.weeks, e.weekend_gross, e.theaters, e.total_gross, e.long_weekend, e.is_estimate
FROM entries AS e
UNION ALL
SELECT chart, opt, release_id, title_id, day, until, v, v, v, 1, false,
       weekend_end, weeks, weekend_gross, theaters, total_gross, long_weekend, is_estimate
FROM widest
UNION ALL
SELECT 'second_drop', CAST(s.least_theaters AS VARCHAR), d.release_id, d.title_id, d.weekend_end,
       DATE '9999-12-31', d.change, d.change, d.change, 1, false,
       d.weekend_end, d.weeks, d.weekend_gross, d.theaters, d.total_gross, false, d.is_estimate
FROM drops AS d
JOIN scales AS s ON d.opened_in >= s.least_theaters
UNION ALL
SELECT k.chart, CAST(r.amount // 1000000 AS VARCHAR), r.release_id, r.title_id, r.weekend_end, DATE '9999-12-31',
       r.weeks, r.weeks, r.weeks, k.dir, false,
       r.weekend_end, r.weeks, r.weekend_gross, r.theaters, r.total_gross, r.long_weekend, r.is_estimate
FROM reached AS r
CROSS JOIN (VALUES ('fastest', -1), ('slowest', 1)) AS k(chart, dir)
UNION ALL
SELECT chart, opt, release_id, title_id, day, DATE '9999-12-31', v_nominal, v_cpi, v_admissions, dir, money,
       weekend_end, weeks, weekend_gross, theaters, total_gross, false, is_estimate
FROM daily_entries
)
SELECT a.*,
       CASE WHEN t.mpaa IN ('G', 'PG', 'PG-13', 'R', 'NC-17') THEN t.mpaa END AS mpaa,
       coalesce(t.mpaa NOT IN ('Unknown', 'Not Yet Rated'), false) AS rating_known,
       oa.month, oa.season
FROM all_entries AS a
LEFT JOIN titles AS t USING (title_id)
LEFT JOIN opening_attrs AS oa USING (release_id)
