-- A tiny synthetic dataset for the day chart and a film's day-by-day run (day_chart.sql,
-- film_days.sql): fictional films and numbers, never deployed. etl/tests/test_queries.py (duckdb)
-- and src/queries/daily.test.ts (DuckDB-WASM) both load it.
--
-- Five releases of four films ($M; theaters in brackets):
--   bravo    "Test Day Bravo", Nowhere Films (no studio row), opened Fri 2003-04-25:
--              Fri 04-25 10 [3,000], Sat 12, Sun 8, Mon 2, Tue 2.5, Wed 2, Thu 05-01 1.5 (to date 38),
--              Fri 05-02 5 [3,100], Sat 05-03 6 (to date 49), then no more
--   alpha    "Test Day Alpha", Fictional Pictures, opened Fri 2003-05-02:
--              Fri 05-02 20 [3,500], Sat 25, Sun 05-04 15 (an estimate, on a day Box Office Mojo
--              notes as "Test Day Off"; to date 60)
--   charlie  "Test Day Charlie", Fictional Pictures, opened Fri 2003-05-02:
--              Fri 05-02 5 [1,000] (tied with bravo), Sat 05-03 listed with no figure, Sun 05-04 1
--   charlie's "2010 Re-release" (charted as "Test Day Charlie Again"):
--              Fri 2010-08-27 0.5 [300], Sat 2010-08-28 0.6
--   delta    "Test Day Delta", Fictional Pictures, opened Fri 2010-08-27: that day 0.2 [100], then no
--              page saved since, so Sat 2010-08-28 is a thin day (one film, after two)
--
-- Expected day charts (rank, film, gross, last rank, gross the day before, gross a week before):
--   2003-05-02  1 alpha 20 (-, -, -); 2 bravo 5 (1, 1.5, 10); 2 charlie 5 (-, -, -)
--               prev day 05-01, next 05-03; first day 2003-04-25, last 2010-08-28
--   2003-05-03  1 alpha 25 (1, 20, -); 2 bravo 6 (2, 5, 12): charlie's day has no figure
--   2003-05-04  1 alpha 15 (1, 25, -, an estimate); 2 charlie 1 (-, -, -); holiday "Test Day Off"
--   2010-08-27  1 charlie 0.5 (-, -, -); 2 delta 0.2 (-, -, -)
--   2003-05-10  snaps back to 2003-05-04 (next day 2010-08-27); 1999-01-01 forward to 2003-04-25
--               (bravo alone, no prev day); 2026-01-01 back to 2010-08-28 (charlie's re-release, its
--               label, its charted title, yesterday's 0.5; no next day)
-- Full days (day_chart's full_day): films a day 1 (Apr 25 to May 1), 3, 2, 2, then 2 and 1. Every
--   day is full but 2010-08-28 (1 film, under two thirds of the 2 the day before), so full_day is
--   2010-08-27 on every chart, and no date (NULL) opens on it (next day 2010-08-28, the last day).
-- Expected runs (film_days): charlie 2003-05-02 (day 1, 5), 2003-05-04 (day 3, 1, nothing the day
--   before), 2010-08-27 (day 1, 0.5, "2010 Re-release"), 2010-08-28 (day 2, 0.6, 0.5 the day before);
--   bravo's nine days, 05-02 with 1.5 the day before and 10 a week before.
CREATE TABLE titles (title_id VARCHAR, wikidata_qid VARCHAR, title VARCHAR, year INTEGER,
                     release_date DATE, distributor VARCHAR, genres VARCHAR, mpaa VARCHAR,
                     pre1982_baseline_gross DOUBLE, baseline_is_rental BOOLEAN, baseline_source VARCHAR);
INSERT INTO titles VALUES
    ('day_alpha', NULL, 'Test Day Alpha', 2003, DATE '2003-05-02', 'Fictional Pictures', NULL, 'PG-13', NULL, NULL, NULL),
    ('day_bravo', NULL, 'Test Day Bravo', 2003, DATE '2003-04-25', 'Nowhere Films', NULL, 'R', NULL, NULL, NULL),
    ('day_charlie', NULL, 'Test Day Charlie', 2003, DATE '2003-05-02', 'Fictional Pictures', NULL, 'PG', NULL, NULL, NULL),
    ('day_delta', NULL, 'Test Day Delta', 2010, DATE '2010-08-27', 'Fictional Pictures', NULL, 'R', NULL, NULL, NULL);

CREATE TABLE releases (release_id VARCHAR, title_id VARCHAR, label VARCHAR, release_date DATE,
                       title VARCHAR, distributor VARCHAR, first_weekend DATE, last_weekend DATE,
                       weekends INTEGER, is_rerelease BOOLEAN, source VARCHAR, match_method VARCHAR);
INSERT INTO releases VALUES
    ('rel_day_alpha', 'day_alpha', NULL, DATE '2003-05-02', 'Test Day Alpha', 'Fictional Pictures',
     DATE '2003-05-04', DATE '2003-05-04', 1, false, 'bom_weekend', 'release_page'),
    ('rel_day_bravo', 'day_bravo', NULL, DATE '2003-04-25', 'Test Day Bravo', 'Nowhere Films',
     DATE '2003-04-27', DATE '2003-05-04', 2, false, 'bom_weekend', 'release_page'),
    ('rel_day_charlie', 'day_charlie', NULL, DATE '2003-05-02', 'Test Day Charlie', 'Fictional Pictures',
     DATE '2003-05-04', DATE '2003-05-04', 1, false, 'bom_weekend', 'release_page'),
    ('rel_day_charlie2', 'day_charlie', '2010 Re-release', DATE '2010-08-27', 'Test Day Charlie Again',
     'Fictional Pictures', DATE '2010-08-29', DATE '2010-08-29', 1, true, 'bom_weekend', 'release_page'),
    ('rel_day_delta', 'day_delta', NULL, DATE '2010-08-27', 'Test Day Delta', 'Fictional Pictures',
     DATE '2010-08-29', DATE '2010-08-29', 1, false, 'bom_weekend', 'release_page');

CREATE TABLE studios (distributor VARCHAR, studio_id VARCHAR, studio VARCHAR, source VARCHAR,
                      source_url VARCHAR);
INSERT INTO studios VALUES
    ('Fictional Pictures', 'fictional-pictures', 'Fictional Pictures', 'A fictional source', NULL);

CREATE TABLE daily (release_id VARCHAR, day DATE, day_num INTEGER, gross BIGINT, theaters INTEGER, to_date BIGINT,
                    rank INTEGER, is_estimate BOOLEAN, label VARCHAR, source VARCHAR, capture_url VARCHAR);
INSERT INTO daily VALUES
    ('rel_day_bravo', DATE '2003-04-25', 1, 10000000, 3000, 10000000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-04-26', 2, 12000000, 3000, 22000000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-04-27', 3, 8000000, 3000, 30000000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-04-28', 4, 2000000, 3000, 32000000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-04-29', 5, 2500000, 3000, 34500000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-04-30', 6, 2000000, 3000, 36500000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-05-01', 7, 1500000, 3000, 38000000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-05-02', 8, 5000000, 3100, 43000000, 2, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_bravo', DATE '2003-05-03', 9, 6000000, 3100, 49000000, 2, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/bravo'),
    ('rel_day_alpha', DATE '2003-05-02', 1, 20000000, 3500, 20000000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/alpha'),
    ('rel_day_alpha', DATE '2003-05-03', 2, 25000000, 3500, 45000000, 1, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/alpha'),
    ('rel_day_alpha', DATE '2003-05-04', 3, 15000000, 3500, 60000000, 1, true, 'Test Day Off', 'old_daily', 'https://web.archive.org/web/1/example.invalid/alpha'),
    ('rel_day_charlie', DATE '2003-05-02', 1, 5000000, 1000, 5000000, 3, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/charlie'),
    ('rel_day_charlie', DATE '2003-05-03', 2, NULL, 1000, NULL, NULL, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/charlie'),
    ('rel_day_charlie', DATE '2003-05-04', 3, 1000000, 1000, 7000000, 4, NULL, NULL, 'old_daily', 'https://web.archive.org/web/1/example.invalid/charlie'),
    ('rel_day_charlie2', DATE '2010-08-27', 1, 500000, 300, 500000, 12, false, NULL, 'release_page', 'https://web.archive.org/web/2/example.invalid/charlie2'),
    ('rel_day_charlie2', DATE '2010-08-28', 2, 600000, 300, 1100000, 11, false, NULL, 'release_page', 'https://web.archive.org/web/2/example.invalid/charlie2'),
    ('rel_day_delta', DATE '2010-08-27', 1, 200000, 100, 200000, 14, false, NULL, 'release_page', 'https://web.archive.org/web/2/example.invalid/delta');
