-- film(title_id)
--
-- One film's titles.parquet row, with its releases and charted weekends counted and its latest
-- totals (each measure's value on its last title_cume row; NULL where that row has none).
--   $1 title_id
--
-- first_as_of / last_as_of are its first and last title_cume dates; baseline says its totals
-- include a pre-1982 baseline. opening_weekend is the weekend its Box Office Game plays, found as
-- game.sql finds it: the first chart of its original run, within 10 days of its release date
-- (NULL when it has none, as for a film that opened before 1982). first_run_end is the last chart of
-- its first run: the last weekend of its earliest release that isn't a re-release, if that release
-- began within a year of its release date (a run carried into 1982 counts; a re-issue charted
-- decades later doesn't). studio_id is the studio its distributor counts toward (studios.parquet).
-- later_runs_only says its totals leave out what it made before 1982, when our weekend charts
-- begin: it opened before then, has no pre-1982 baseline, and none of its releases is its original
-- one, dated within a year of its release date (a run carried into 1982, or a late run Box Office
-- Mojo files under the original release, holds the earlier money; a re-issue carried in from 1981
-- holds only its own), and its totals don't start on 1 Jan 1982 (a late run whose weeks counter
-- goes back before 1982, as Jaws' one weekend of December 2024 does to June 1975, carries its
-- lifetime total, which cume dates 1 Jan 1982 when the release itself isn't dated back then).
-- It is NULL for a film that never charted or has no date. charted_releases leaves out the releases
-- that never reached a weekend chart.
-- uncharted_gross is the total of its releases that never reached a weekend chart (releases.source
-- 'yearly_chart': Box Office Mojo had no weekend figures for them, only the total on its yearly
-- chart), and uncharted_source where that's from; they count in no ranking, so cume_nominal leaves
-- them out. NULL when it has none.
-- No row when the title doesn't exist.
WITH cume AS (
    SELECT title_id, min(as_of) AS first_as_of, max(as_of) AS last_as_of,
           arg_max_null(cume_nominal, as_of) AS cume_nominal,
           arg_max_null(cume_cpi, as_of) AS cume_cpi,
           arg_max_null(cume_admissions, as_of) AS cume_admissions,
           bool_or(baseline) AS baseline
    FROM title_cume
    WHERE title_id = CAST($1 AS VARCHAR)
    GROUP BY title_id
),
rel AS (
    SELECT title_id, count(*) AS releases,
           count(*) FILTER (WHERE source IS DISTINCT FROM 'yearly_chart') AS charted_releases,
           CAST(sum(weekends) AS BIGINT) AS weekends,
           min(first_weekend) AS first_weekend, max(last_weekend) AS last_weekend,
           min(release_date) AS earliest_release,
           min(first_weekend) FILTER (WHERE NOT coalesce(is_rerelease, false)) AS original_first,
           arg_min(last_weekend, first_weekend) FILTER (WHERE NOT coalesce(is_rerelease, false)) AS original_last,
           CAST(sum(final_gross) FILTER (WHERE source = 'yearly_chart') AS BIGINT) AS uncharted_gross,
           string_agg(DISTINCT final_source, '; ') FILTER (WHERE source = 'yearly_chart') AS uncharted_source
    FROM releases
    WHERE title_id = CAST($1 AS VARCHAR)
    GROUP BY title_id
)
SELECT t.title_id, t.wikidata_qid, t.title, t.year, t.release_date, t.distributor, st.studio_id, t.genres,
       t.mpaa, t.pre1982_baseline_gross, t.baseline_is_rental, t.baseline_source,
       c.first_as_of, c.last_as_of, c.cume_nominal, c.cume_cpi, c.cume_admissions, c.baseline,
       r.releases, r.charted_releases, r.weekends, r.first_weekend, r.last_weekend, r.uncharted_gross, r.uncharted_source,
       CASE WHEN t.release_date IS NULL OR r.original_first <= t.release_date + INTERVAL 10 DAY
            THEN r.original_first END AS opening_weekend,
       CASE WHEN t.release_date IS NULL OR r.original_first <= t.release_date + INTERVAL 1 YEAR
            THEN r.original_last END AS first_run_end,
       CASE WHEN r.charted_releases > 0
            THEN coalesce(t.release_date, make_date(t.year, 1, 1)) < DATE '1982-01-01'
                 AND t.pre1982_baseline_gross IS NULL
                 AND NOT coalesce(r.earliest_release
                                  <= coalesce(t.release_date, make_date(t.year, 12, 31)) + INTERVAL 1 YEAR, false)
                 AND NOT coalesce(c.first_as_of <= DATE '1982-01-01', false)
            END AS later_runs_only
FROM titles AS t
LEFT JOIN cume AS c USING (title_id)
LEFT JOIN rel AS r USING (title_id)
LEFT JOIN studios AS st ON st.distributor = t.distributor
WHERE t.title_id = CAST($1 AS VARCHAR)
