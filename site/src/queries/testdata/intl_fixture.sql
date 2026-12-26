-- A tiny synthetic dataset for a film's overseas run and markets (film_intl_weekends.sql,
-- film_intl_markets.sql): fictional films and numbers, never deployed. etl/tests/test_queries.py
-- (duckdb) and src/queries/intl.test.ts (DuckDB-WASM) both load it.
--
-- Four releases of three films ($M):
--   alpha            "Test Abroad Alpha", opened 2009-12-20 here. Overseas weekends (territories in
--                    brackets): Dec 18-20 2009 100 [40], to date 100; Dec 25-27 80 [60], 250;
--                    Jan 1-3 2010 60 [61], 240 (down: a market revised); Jan 15-17 10 [5], 260
--                    (no weekend Jan 8-10, so no gross the weekend before). Markets: Foreign total
--                    300 (as of 2010-03-01), UK (Fox) 120 final, France (Fox) 90 as of 2010-02-01,
--                    Japan with no total.
--   alpha's "2012 Re-release": Foreign total 20, Germany 20 (read from its weekend page: no
--                    distributor, no opening); one overseas weekend, Aug 24-26 2012 5 [3], 20.
--   bravo            "Test Abroad Bravo": no overseas figures.
--   charlie          "Test Abroad Charlie", opened 2023: from its title page (no distributor, no country
--                    codes): Foreign total 70, Spain 40 (opening 10), Peru 30, all as of 2025-01-03.
CREATE TABLE releases (release_id VARCHAR, title_id VARCHAR, label VARCHAR, release_date DATE,
                       title VARCHAR, first_weekend DATE);
INSERT INTO releases VALUES
    ('rel_abroad_alpha', 'abroad_alpha', NULL, DATE '2009-12-18', 'Test Abroad Alpha', DATE '2009-12-20'),
    ('rel_abroad_alpha2', 'abroad_alpha', '2012 Re-release', DATE '2012-08-24', 'Test Abroad Alpha', DATE '2012-08-26'),
    ('rel_abroad_bravo', 'abroad_bravo', NULL, DATE '2010-01-01', 'Test Abroad Bravo', DATE '2010-01-03'),
    ('rel_abroad_charlie', 'abroad_charlie', NULL, DATE '2023-07-21', 'Test Abroad Charlie', DATE '2023-07-23');

CREATE TABLE intl_markets (release_id VARCHAR, country_code VARCHAR, country VARCHAR, distributor VARCHAR,
                           release_date DATE, opening BIGINT, total BIGINT, as_of DATE, is_final BOOLEAN,
                           page VARCHAR, capture_url VARCHAR);
INSERT INTO intl_markets VALUES
    ('rel_abroad_alpha2', '00', 'Foreign total', NULL, DATE '2012-08-24', NULL, 20000000, NULL, false, 'weekend_page', 'https://web.archive.org/web/2/example.invalid/alpha2'),
    ('rel_abroad_alpha2', 'DE', 'Germany', NULL, DATE '2012-08-24', NULL, 20000000, NULL, false, 'weekend_page', 'https://web.archive.org/web/2/example.invalid/alpha2'),
    ('rel_abroad_alpha', 'JP', 'Japan', 'Fox', DATE '2010-02-20', NULL, NULL, NULL, false, 'foreign_tab', 'https://web.archive.org/web/1/example.invalid/alpha'),
    ('rel_abroad_alpha', 'FR', 'France', 'Fox', DATE '2009-12-16', 30000000, 90000000, DATE '2010-02-01', false, 'foreign_tab', 'https://web.archive.org/web/1/example.invalid/alpha'),
    ('rel_abroad_alpha', '00', 'Foreign total', NULL, DATE '2009-12-16', 100000000, 300000000, DATE '2010-03-01', false, 'foreign_tab', 'https://web.archive.org/web/1/example.invalid/alpha'),
    ('rel_abroad_alpha', 'UK', 'United Kingdom', 'Fox', DATE '2009-12-17', 40000000, 120000000, NULL, true, 'foreign_tab', 'https://web.archive.org/web/1/example.invalid/alpha'),
    ('rel_abroad_charlie', NULL, 'Peru', NULL, DATE '2023-07-20', NULL, 30000000, DATE '2025-01-03', false, 'title_page', 'https://web.archive.org/web/3/example.invalid/charlie'),
    ('rel_abroad_charlie', NULL, 'Spain', NULL, DATE '2023-07-20', 10000000, 40000000, DATE '2025-01-03', false, 'title_page', 'https://web.archive.org/web/3/example.invalid/charlie'),
    ('rel_abroad_charlie', '00', 'Foreign total', NULL, NULL, NULL, 70000000, DATE '2025-01-03', false, 'title_page', 'https://web.archive.org/web/3/example.invalid/charlie');

CREATE TABLE intl_weekends (release_id VARCHAR, weekend_start DATE, weekend_end DATE, week INTEGER, rank INTEGER,
                            weekend_gross BIGINT, territories INTEGER, to_date BIGINT, capture_url VARCHAR);
INSERT INTO intl_weekends VALUES
    ('rel_abroad_alpha2', DATE '2012-08-24', DATE '2012-08-26', 1, 9, 5000000, 3, 20000000, 'https://web.archive.org/web/2/example.invalid/alpha2-wk'),
    ('rel_abroad_alpha', DATE '2010-01-15', DATE '2010-01-17', 5, NULL, 10000000, 5, 260000000, 'https://web.archive.org/web/1/example.invalid/alpha-wk'),
    ('rel_abroad_alpha', DATE '2009-12-25', DATE '2009-12-27', 2, 1, 80000000, 60, 250000000, 'https://web.archive.org/web/1/example.invalid/alpha-wk'),
    ('rel_abroad_alpha', DATE '2009-12-18', DATE '2009-12-20', 1, 1, 100000000, 40, 100000000, 'https://web.archive.org/web/1/example.invalid/alpha-wk'),
    ('rel_abroad_alpha', DATE '2010-01-01', DATE '2010-01-03', 3, 2, 60000000, 61, 240000000, 'https://web.archive.org/web/1/example.invalid/alpha-wk');
