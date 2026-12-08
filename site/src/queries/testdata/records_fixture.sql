-- A tiny synthetic dataset for the record charts (record_entries.sql, records.sql,
-- film_records.sql): fictional films and numbers, never deployed. etl/tests/test_queries.py
-- (duckdb) and src/queries/records.test.ts (DuckDB-WASM) both load it.
--
-- Three releases:
--   big   "Test Record Big", R, opened Fri 2019-07-05 (archived charts):
--           2019-07-07 wk 1  $150M in 4,000 theaters, total $150M
--           2019-07-14 wk 2   $60M in 4,100,          total $250M
--           2019-07-21 wk 3   $30M in 3,900,          total $300M
--   wide  "Test Record Wide", PG-13, opened Fri 2019-07-12 (archived charts):
--           2019-07-14 wk 1   $40M in 4,200, total $40M
--           2019-07-21 wk 2   $30M in 4,300, total $100M
--   old   "Test Record Old", PG, opened Fri 1985-05-24 (stat695data):
--           1985-05-27 wk 1   $20M in 1,850 (a Monday: a four-day holiday chart; stat695data had
--                             no count, it was read from the archived chart: theaters_capture_url)
--           1985-06-02 wk 2   $10M in 900, total $35M
--         On 1985-06-02 another stat695 row (no title) has no count and no chart that settled it,
--         so that weekend's counts aren't all known and the theater charts leave the weekend out.
-- CPI-U: 1985-05 100 and 2019-07 250 (no 1985-06: it takes May's); tickets $4 in 1985, $10 in 2019.
--
-- Expected on 2019-07-21:
--   opening        big $150M (CPI dollars 60M, 15M tickets), wide $40M, old $20M (four-day)
--                  [rated R: big alone; July: big, wide; summer: all three (summer 1985 began May 3)]
--   weekend 2      big $60M, wide $30M, old $10M; weekend 3: big $30M
--   widest_opening wide 4,200, big 4,000, old 1,850
--   widest         wide 4,300 (from 07-21; 4,200 from 07-14), big 4,100 (from 07-14; 4,000 on 07-07
--                  until then, and 3,900 isn't wider), old 1,850 (its 900 on 06-02 is left out)
--   opening_avg    big $37,500, old $10,810.81, wide $9,523.81
--   weekend_avg    big $37,500 (wk 1), big $14,634.15 (wk 2), old $10,810.81, wide $9,523.81,
--                  big $7,692.31, wide $6,976.74 (old's wk 2, $11,111.11, is left out with its weekend)
--   second_drop    wide -25%, big -60%, on all three scales (both opened in 3,000+); old has none
--                  (its opening is a four-day chart)
--   fastest $100M  big 1 weekend, wide 2; $150M and $200M big 1 and 2 weekends; $250M big 2; $300M big 3
--   slowest $100M  wide 2, big 1
-- On 2019-07-10 only big's first weekend counts beside old's: its opening, widest opening and
-- widest (4,000), its averages, and $100M and $150M in 1 weekend.
-- Big's places on 2019-07-21 (film_records): 1st of every chart and split it's on, except widest
-- opening and widest (2nd of 3, 1st of 1 among R), second drops (2nd of 2) and slowest to $100M
-- (2nd of 2).
CREATE TABLE titles (title_id VARCHAR, wikidata_qid VARCHAR, title VARCHAR, year INTEGER,
                     release_date DATE, distributor VARCHAR, genres VARCHAR, mpaa VARCHAR,
                     pre1982_baseline_gross DOUBLE, baseline_is_rental BOOLEAN, baseline_source VARCHAR);
INSERT INTO titles VALUES
    ('rec_big', NULL, 'Test Record Big', 2019, DATE '2019-07-05', NULL, NULL, 'R', NULL, NULL, NULL),
    ('rec_wide', NULL, 'Test Record Wide', 2019, DATE '2019-07-12', NULL, NULL, 'PG-13', NULL, NULL, NULL),
    ('rec_old', NULL, 'Test Record Old', 1985, DATE '1985-05-24', NULL, NULL, 'PG', NULL, NULL, NULL);

CREATE TABLE releases (release_id VARCHAR, title_id VARCHAR, label VARCHAR, release_date DATE,
                       title VARCHAR, distributor VARCHAR, first_weekend DATE, last_weekend DATE,
                       weekends INTEGER, is_rerelease BOOLEAN, source VARCHAR, match_method VARCHAR);
INSERT INTO releases VALUES
    ('rel_big', 'rec_big', NULL, DATE '2019-07-05', 'Test Record Big', NULL,
     DATE '2019-07-07', DATE '2019-07-21', 3, false, 'bom_weekend', 'release_page'),
    ('rel_wide', 'rec_wide', NULL, DATE '2019-07-12', 'Test Record Wide', NULL,
     DATE '2019-07-14', DATE '2019-07-21', 2, false, 'bom_weekend', 'release_page'),
    ('rel_old', 'rec_old', NULL, DATE '1985-05-24', 'Test Record Old', NULL,
     DATE '1985-05-27', DATE '1985-06-02', 2, false, 'stat695', 'p1237');

CREATE TABLE snapshots (weekend_end DATE, release_id VARCHAR, title_id VARCHAR, rank INTEGER,
                        weekend_gross BIGINT, theaters INTEGER, total_gross BIGINT, weeks INTEGER,
                        source VARCHAR, capture_url VARCHAR, is_estimate BOOLEAN,
                        theaters_capture_url VARCHAR);
INSERT INTO snapshots VALUES
    (DATE '1985-05-27', 'rel_old', 'rec_old', 1, 20000000, 1850, 20000000, 1, 'stat695', NULL, false,
     'https://web.archive.org/web/3/example.invalid/chart'),
    (DATE '1985-06-02', 'rel_old', 'rec_old', 1, 10000000, 900, 35000000, 2, 'stat695', NULL, false, NULL),
    (DATE '1985-06-02', 'rel_gap', NULL, 2, 500000, NULL, 500000, 1, 'stat695', NULL, false, NULL),
    (DATE '2019-07-07', 'rel_big', 'rec_big', 1, 150000000, 4000, 150000000, 1, 'wayback', NULL, false, NULL),
    (DATE '2019-07-14', 'rel_big', 'rec_big', 1, 60000000, 4100, 250000000, 2, 'wayback', NULL, false, NULL),
    (DATE '2019-07-14', 'rel_wide', 'rec_wide', 2, 40000000, 4200, 40000000, 1, 'wayback', NULL, false, NULL),
    (DATE '2019-07-21', 'rel_big', 'rec_big', 1, 30000000, 3900, 300000000, 3, 'wayback', NULL, false, NULL),
    (DATE '2019-07-21', 'rel_wide', 'rec_wide', 2, 30000000, 4300, 100000000, 2, 'wayback', NULL, true, NULL);

CREATE TABLE cpi (month DATE, cpi DOUBLE, is_interpolated BOOLEAN);
INSERT INTO cpi VALUES
    (DATE '1985-05-01', 100.0, false),
    (DATE '2019-07-01', 250.0, false);

CREATE TABLE ticket_prices (year INTEGER, avg_price DOUBLE, source VARCHAR, is_interpolated BOOLEAN);
INSERT INTO ticket_prices VALUES
    (1985, 4.0, 'A fictional price', false),
    (2019, 10.0, 'A fictional price', false);
