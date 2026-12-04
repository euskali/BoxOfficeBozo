-- checks_unmatched(limit)
--
-- Releases not matched to a Wikidata film (match_method 'unmatched'), biggest first. They keep
-- a bb_ title_id and a film page of their own, with no credits.
--   $1 limit    BIGINT, how many to list (checks_summary counts them all)
--
-- gross is the release's latest running total (NULL if it never had one); title is as charted.
WITH latest AS (
    SELECT release_id, arg_max(total_gross, weekend_end) AS gross
    FROM snapshots
    WHERE total_gross IS NOT NULL
    GROUP BY release_id
)
SELECT r.release_id, r.title_id, coalesce(r.title, r.release_id) AS title, r.label, r.distributor,
       r.first_weekend, r.last_weekend, r.weekends, l.gross
FROM releases AS r
LEFT JOIN latest AS l USING (release_id)
WHERE r.match_method = 'unmatched'
ORDER BY l.gross DESC NULLS LAST, r.release_id
LIMIT CAST($1 AS BIGINT)
