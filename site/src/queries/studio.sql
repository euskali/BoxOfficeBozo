-- studio(studio_id)
--
-- One studio (studios.parquet) and the distributor names it charted under, each with its number
-- of releases and the weekends they charted from and to. A name grouped into the studio by
-- data/manual/distributor_groups.csv has that row's source; the studio's own name has none. A release
-- that never reached a weekend chart (source 'yearly_chart') isn't counted: it charted under no name.
--   $1 studio_id
SELECT s.studio_id, s.studio, s.distributor, s.source, s.source_url,
       count(r.release_id) FILTER (WHERE r.source IS DISTINCT FROM 'yearly_chart') AS releases,
       min(r.first_weekend) AS first_weekend, max(r.last_weekend) AS last_weekend
FROM studios AS s
LEFT JOIN releases AS r ON r.distributor = s.distributor
WHERE s.studio_id = CAST($1 AS VARCHAR)
GROUP BY s.studio_id, s.studio, s.distributor, s.source, s.source_url
ORDER BY first_weekend NULLS LAST, s.distributor
