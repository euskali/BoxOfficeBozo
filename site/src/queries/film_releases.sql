-- film_releases(title_id)
--
-- A film's releases (the original run, re-issues, special editions), oldest first, each with its
-- last charted total gross, and the studio its distributor counts toward (studios.parquet).
-- final_gross is the run's final total where the weekend charts stop short of it (final_source says
-- where it's from: a cited row of data/manual/release_final_totals.csv, or an archived Box Office Mojo
-- page the build read): the film's totals count the rest from the weekend after the release's last chart.
--   $1 title_id
SELECT r.release_id, r.label, r.release_date, r.title, r.distributor, st.studio_id, r.first_weekend,
       r.last_weekend, r.weekends, r.is_rerelease, r.source, s.total_gross, r.final_gross, r.final_source
FROM releases AS r
LEFT JOIN studios AS st ON st.distributor = r.distributor
LEFT JOIN (
    SELECT release_id, arg_max(total_gross, weekend_end) AS total_gross
    FROM snapshots
    WHERE title_id = CAST($1 AS VARCHAR)
    GROUP BY release_id
) AS s USING (release_id)
WHERE r.title_id = CAST($1 AS VARCHAR)
ORDER BY coalesce(r.release_date, r.first_weekend), r.release_id
