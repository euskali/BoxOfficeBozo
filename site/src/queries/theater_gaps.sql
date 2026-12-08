-- theater_gaps()
--
-- stat695data's weekends (1982 to 2016) whose theater counts aren't all known, which the theater
-- record charts leave out (record_entries.sql, by the same rule): how many, the first and the
-- last. stat695data has no count of 1,000 or more; the build reads those from the archived chart
-- each weekend was scraped from (snapshots.theaters_capture_url, set too where that chart lists a
-- film with no count). One row; weekends is 0 once every chart has given every count.
WITH weekends AS (
    SELECT weekend_end, bool_and(theaters IS NOT NULL OR theaters_capture_url IS NOT NULL) AS settled
    FROM snapshots
    WHERE source = 'stat695'
    GROUP BY weekend_end
)
SELECT count(*) FILTER (WHERE NOT settled) AS weekends,
       min(weekend_end) FILTER (WHERE NOT settled) AS first_weekend,
       max(weekend_end) FILTER (WHERE NOT settled) AS last_weekend
FROM weekends
