-- A tiny synthetic dataset for the query tests: fictional films, people and numbers, never
-- deployed. etl/tests/test_queries.py (duckdb) and src/queries/queries.test.ts (DuckDB-WASM)
-- both load it, so the same SQL is checked on the same input in both engines.
--
-- Nominal totals by date (ranks in brackets):
--   1982-01-01  echo 250 (baseline)            [echo 1]
--   1990-01-07  alpha 100                      [echo 1, alpha 2]
--   1990-01-14  alpha 300                      [alpha 1, echo 2]
--   1991-01-06  bravo 200, charlie 50          [alpha 1, echo 2, bravo 3, charlie 4]
--   1991-01-13  bravo 400, charlie 300         [bravo 1, alpha 2, charlie 2, echo 4]
--   1993-01-03  foxtrot 80                     [... foxtrot 5]
--   1993-01-10  foxtrot 120                    [... foxtrot 5]
--   1995-06-04  delta 1000                     [delta 1, bravo 2, alpha 3, charlie 3, echo 5, foxtrot 6]
-- foxtrot's second row has no CPI dollars or admissions (unpriceable), so from 1993-01-10 it has
-- no value in those measures: the leaderboard leaves it out and its timeline rank is NULL.
-- golf ("The Golf Picture") and hotel ("9 Hotel Nights") never charted: they have titles rows
-- only, for browsing (G and #) and search.
-- india ("Unmatched India Picture", bb_india) is a release that wasn't matched to a film. It
-- charted 2nd on 1990-01-07 and 1990-01-14, and its running total went down from 60 to 55, for
-- the data checks. It has no title_cume rows, so the rankings above leave it out.
-- Data checks: 5 charts from 1990-01-07 to 1995-06-04; 278 Sundays without one (1990-01-21 to
-- 1990-12-30 and 1991-01-20 to 1995-05-28); 1 chart with an estimate (1995-06-04). Latest totals
-- add up to 300 + 400 + 300 + 1000 + 55 = 2055, of which india's 55 is unmatched.
-- Blank Check: alpha (main 101), charlie (main 102 and Patreon SF050) and delta (main 103) were
-- covered, and a TV episode (Patreon SF025) matched no film. Openings: alpha 1990-01-07 (1st,
-- with india 2nd), charlie 1991-01-06 (2nd, under bravo); delta has only a re-release, so no
-- opening and no game unless a date is given. TMDB hints (film_info) for bravo (a tagline and one
-- more, two studios) and charlie (genres only: titles has none for it).
-- Worldwide (worldwide): delta is on the lifetime chart (5000: 1000 domestic, 4000 international),
-- and so is "Test Abroad Hit" (3000), which never opened in the US (no title). Yearly charts:
-- 1990 alpha 900 (old site, rounded) and "Test Import Picture" 100 (unmatched, no domestic); 1991
-- bravo 1000 and charlie 450 (rounded); 1995 delta 4500; 1997 alpha's re-release 200. All time:
-- delta 5000 (lifetime), Test Abroad Hit 3000 (lifetime), alpha 1100 (two yearly charts), bravo
-- 1000, charlie 450; the unmatched yearly film isn't in it.
-- Trade lists: Test Weekly's lists of 1980-01-02 (3 films: echo 1st, an old picture no film
-- matched, and one matched to a film with no page here) and 1970-01-07 (echo alone). All rentals.
-- Studios: Fictional Pictures released alpha and charlie; Imaginary Films released bravo and
-- delta, and counts Nowhere Films (india's distributor) as one of its names. release_cume has each
-- release's running totals (india's too). Studio totals, nominal (CPI dollars, admissions):
--   1990-01-07  Fictional 100, Imaginary 60                  [Fictional 1, Imaginary 2]
--   1991-01-06  Fictional 350, Imaginary 255
--   1991-01-13  Fictional 600, Imaginary 455
--   1995-06-04  Imaginary 1455 (1142.5, 437.5), 3 films      [Imaginary 1, Fictional 2]
--               Fictional 600 (720, 270), 2 films
-- Production companies (title_companies): C1 "Test Productions One" made alpha, bravo and golf; C2
-- "Test Productions Two" made bravo, delta and echo; C3 (no name) made foxtrot; charlie has none.
-- Namesakes, with no charted films: C4 "Test Productions Two" made hotel (films 1997, C2's are
-- 1975-1995); C5 and C6 "Test Productions One" made golf (both 1996, so only their IDs differ;
-- C1's are 1990-1996).
-- Company totals, from the films' totals above:
--   1990-01-07  C2 250, C1 100                               [C2 1, C1 2]
--   1991-01-13  C1 700, C2 650                               [C1 1, C2 2]
--   1995-06-04  C2 1650 (1660 CPI dollars), 3 films          [C2 1, C1 2, C3 3]
--               C1 700 (810), 2 films (golf never charted); C3 120 (no CPI dollars, so unranked in CPI)
-- Genres (title_genres) mirror the companies: G1 "Test Comedy" has alpha and bravo; G2 "Test Drama"
-- has bravo, delta and echo; G3 (no name) has foxtrot; G4 "Test Western" has golf alone (1996, never
-- charted); charlie has none. So the genre totals are the company totals above: G1 as C1, G2 as C2,
-- G3 as C3, and G4 has none.
-- Franchises (title_franchises): F1 "Test Saga" is echo, alpha and delta (and is Wikidata's F9 too);
-- F2 "Test Duology" is alpha and bravo; F4 (no name) is charlie and foxtrot. Namesakes, never
-- charted: F3 and F5 "Test Saga" are golf and hotel (both 1996-1997, so only their IDs differ;
-- F1's are 1975-1995). A franchise is ranked once two of its films have a total.
--   1982-01-01  none (F1 has echo alone)
--   1990-01-07  F1 350 (echo and alpha); F2 has alpha alone     [F1 1]
--   1991-01-13  F2 700, F1 550; F4 has charlie alone            [F2 1, F1 2]
--   1995-06-04  F1 1550 (1750 CPI dollars), 3 films             [F1 1, F2 2, F4 3]
--               F2 700 (810); F4 420 (charlie alone in CPI dollars, so unranked there)
CREATE TABLE titles (title_id VARCHAR, wikidata_qid VARCHAR, title VARCHAR, year INTEGER,
                     release_date DATE, distributor VARCHAR, genres VARCHAR, mpaa VARCHAR,
                     pre1982_baseline_gross DOUBLE, baseline_is_rental BOOLEAN, baseline_source VARCHAR);
INSERT INTO titles VALUES
    ('test_alpha', NULL, 'Test Film Alpha', 1990, DATE '1990-01-05', 'Fictional Pictures', 'Comedy', 'PG', NULL, NULL, NULL),
    ('test_bravo', NULL, 'Test Film Bravo', 1991, DATE '1991-01-04', 'Imaginary Films', 'Drama', 'R', NULL, NULL, NULL),
    ('test_charlie', NULL, 'Test Film Charlie', 1991, DATE '1991-01-04', 'Fictional Pictures', NULL, NULL, NULL, NULL, NULL),
    ('test_delta', NULL, 'Test Film Delta', 1995, DATE '1995-06-02', 'Imaginary Films', NULL, NULL, NULL, NULL, NULL),
    ('test_echo', NULL, 'Test Film Echo', 1975, NULL, NULL, NULL, NULL, 250, true, 'A fictional citation'),
    ('test_foxtrot', NULL, 'Test Film Foxtrot', 1993, NULL, NULL, NULL, NULL, NULL, NULL, NULL),
    ('test_golf', NULL, 'The Golf Picture', 1996, NULL, NULL, NULL, NULL, NULL, NULL, NULL),
    ('test_hotel', NULL, '9 Hotel Nights', 1997, NULL, NULL, NULL, NULL, NULL, NULL, NULL),
    ('bb_india', NULL, 'Unmatched India Picture', 1990, DATE '1990-01-05', 'Nowhere Films', NULL, NULL, NULL, NULL, NULL);

CREATE TABLE title_cume (title_id VARCHAR, as_of DATE, cume_nominal BIGINT, cume_cpi DOUBLE,
                         cume_admissions DOUBLE, baseline BOOLEAN);
INSERT INTO title_cume VALUES
    ('test_echo', DATE '1982-01-01', 250, 600.0, 200.0, true),
    ('test_alpha', DATE '1990-01-07', 100, 150.0, 50.0, false),
    ('test_alpha', DATE '1990-01-14', 300, 450.0, 150.0, false),
    ('test_bravo', DATE '1991-01-06', 200, 180.0, 80.0, false),
    ('test_bravo', DATE '1991-01-13', 400, 360.0, 160.0, false),
    ('test_charlie', DATE '1991-01-06', 50, 45.0, 20.0, false),
    ('test_charlie', DATE '1991-01-13', 300, 270.0, 120.0, false),
    ('test_foxtrot', DATE '1993-01-03', 80, 90.0, 30.0, false),
    ('test_foxtrot', DATE '1993-01-10', 120, NULL, NULL, false),
    ('test_delta', DATE '1995-06-04', 1000, 700.0, 250.0, false);

CREATE TABLE people (person_id VARCHAR, imdb_id VARCHAR, name VARCHAR);
INSERT INTO people VALUES
    ('P1', NULL, 'Test Director One'), ('P2', NULL, 'Test Director Two'),
    ('P3', NULL, 'Test Director Three'), ('P10', NULL, 'Test Actor Ten'),
    ('P11', NULL, 'Test Actor Eleven'), ('P12', NULL, 'Test Actor Twelve'),
    ('P13', NULL, 'Test Actor Thirteen');

-- Bravo and Delta were billed from a Wikipedia Starring list: Bravo's names P11 and not P10, and
-- Delta's names P10 6th (its first five stars aren't in this fixture). Alpha, Charlie and Echo
-- have no list, so their top billed count.
CREATE TABLE credits (title_id VARCHAR, person_id VARCHAR, role VARCHAR, billing INTEGER,
                      billing_source VARCHAR);
INSERT INTO credits VALUES
    ('test_alpha', 'P1', 'director', NULL, NULL),
    ('test_alpha', 'P10', 'actor', 1, 'p1545'),
    ('test_alpha', 'P11', 'actor', 2, 'p1545'),
    ('test_bravo', 'P2', 'director', NULL, NULL),
    ('test_bravo', 'P11', 'actor', 1, 'wikipedia'),
    ('test_bravo', 'P10', 'actor', 5, 'statement_order'),
    ('test_charlie', 'P1', 'director', NULL, NULL),
    ('test_charlie', 'P12', 'actor', 3, 'statement_order'),
    ('test_charlie', 'P13', 'actor', NULL, NULL),
    ('test_delta', 'P2', 'director', NULL, NULL),
    ('test_delta', 'P1', 'director', NULL, NULL),
    ('test_delta', 'P10', 'actor', 6, 'wikipedia'),
    ('test_echo', 'P3', 'director', NULL, NULL),
    ('test_echo', 'P12', 'actor', 1, 'statement_order');

CREATE TABLE releases (release_id VARCHAR, title_id VARCHAR, label VARCHAR, release_date DATE,
                       title VARCHAR, distributor VARCHAR, first_weekend DATE, last_weekend DATE,
                       weekends INTEGER, is_rerelease BOOLEAN, source VARCHAR, match_method VARCHAR,
                       final_gross BIGINT, final_source VARCHAR);
INSERT INTO releases VALUES
    ('rel_alpha', 'test_alpha', NULL, DATE '1990-01-05', 'Test Film Alpha', 'Fictional Pictures',
     DATE '1990-01-07', DATE '1990-01-14', 2, false, 'stat695', 'p1237', NULL, NULL),
    ('rel_bravo', 'test_bravo', NULL, DATE '1991-01-04', 'Test Film Bravo', 'Imaginary Films',
     DATE '1991-01-06', DATE '1991-01-13', 2, false, 'stat695', 'p1237', NULL, NULL),
    ('rel_charlie', 'test_charlie', NULL, DATE '1991-01-04', 'Test Film Charlie', 'Fictional Pictures',
     DATE '1991-01-06', DATE '1991-01-13', 2, false, 'stat695', 'title_year', NULL, NULL),
    ('rel_delta', 'test_delta', 'Special Edition', DATE '1995-06-02', 'Test Film Delta (Special Edition)',
     'Imaginary Films', DATE '1995-06-04', DATE '1995-06-04', 1, true, 'bom_weekend', 'release_page', 1200,
     'Test release summary'),
    ('rel_india', 'bb_india', NULL, DATE '1990-01-05', 'Unmatched India Picture', 'Nowhere Films',
     DATE '1990-01-07', DATE '1990-01-14', 2, false, 'stat695', 'unmatched', NULL, NULL),
    -- On the old yearly chart and no weekend chart: a total, no snapshots, in no ranking.
    ('rel_golf', 'test_golf', NULL, DATE '1996-08-16', 'The Golf Picture', 'Nowhere Films',
     NULL, NULL, 0, false, 'yearly_chart', 'title_year', 900, 'Test yearly chart');

CREATE TABLE snapshots (weekend_end DATE, release_id VARCHAR, title_id VARCHAR, rank INTEGER,
                        weekend_gross BIGINT, theaters INTEGER, total_gross BIGINT, weeks INTEGER,
                        source VARCHAR, capture_url VARCHAR, is_estimate BOOLEAN,
                        theaters_capture_url VARCHAR);
INSERT INTO snapshots VALUES
    (DATE '1990-01-07', 'rel_alpha', 'test_alpha', 1, 100, 10, 100, 1, 'stat695', NULL, false, NULL),
    (DATE '1990-01-07', 'rel_india', 'bb_india', 2, 60, 3, 60, 1, 'stat695', NULL, false, NULL),
    (DATE '1990-01-14', 'rel_alpha', 'test_alpha', 1, 200, 12, 300, 2, 'stat695', NULL, false, NULL),
    (DATE '1990-01-14', 'rel_india', 'bb_india', 2, 10, 3, 55, 2, 'stat695', NULL, false, NULL),
    (DATE '1991-01-06', 'rel_bravo', 'test_bravo', 1, 200, 20, 200, 1, 'stat695', NULL, false,
     'https://web.archive.org/web/2/example.invalid/chart'),
    (DATE '1991-01-06', 'rel_charlie', 'test_charlie', 2, 50, 5, 50, 1, 'stat695', NULL, false, NULL),
    (DATE '1991-01-13', 'rel_charlie', 'test_charlie', 1, 250, 25, 300, 2, 'stat695', NULL, false, NULL),
    (DATE '1991-01-13', 'rel_bravo', 'test_bravo', 2, 200, 20, 400, 2, 'stat695', NULL, false, NULL),
    (DATE '1995-06-04', 'rel_delta', 'test_delta', 1, 1000, 30, 1000, 1, 'wayback',
     'https://web.archive.org/web/1/example.invalid/weekend', true, NULL);

CREATE TABLE cpi (month DATE, cpi DOUBLE, is_interpolated BOOLEAN);
INSERT INTO cpi VALUES
    (DATE '1990-01-01', 127.4, false),
    (DATE '1991-01-01', 134.6, false),
    (DATE '1995-06-01', 152.5, true);

-- Average ticket prices, for record_entries.sql (testdata/records_fixture.sql tests the records).
CREATE TABLE ticket_prices (year INTEGER, avg_price DOUBLE, source VARCHAR, is_interpolated BOOLEAN);
INSERT INTO ticket_prices VALUES
    (1990, 2.0, 'A fictional price', false),
    (1991, 2.5, 'A fictional price', false),
    (1995, 4.0, 'A fictional price', false);

CREATE TABLE blank_check (title_id VARCHAR, wiki_title VARCHAR, note VARCHAR, year INTEGER, episode VARCHAR,
                          episode_no INTEGER, feed VARCHAR, series VARCHAR, page VARCHAR, rating VARCHAR,
                          runtime_minutes INTEGER, match_method VARCHAR);
INSERT INTO blank_check VALUES
    ('test_alpha', 'Test Film Alpha', NULL, 1990, '101', 101, 'main', 'Test Miniseries', 'Test Film Alpha',
     'PG', 100, 'title_year'),
    ('test_charlie', 'Test Film Charlie', NULL, 1991, '102', 102, 'main', 'Test Miniseries',
     'Test Film Charlie', 'R', 110, 'title_year'),
    ('test_delta', 'Test Film Delta', NULL, 1995, '103', 103, 'main', 'Test Miniseries', 'Test Film Delta',
     'PG-13', 120, 'title_year'),
    ('test_charlie', 'Test Film Charlie', NULL, 1991, 'SF050', 50, 'patreon', 'Test Commentaries',
     'Test Film Charlie Commentary', 'R', 110, 'title_year'),
    (NULL, 'A Test TV Episode', 'Test Anthology', 1985, 'SF025', 25, 'patreon', 'Test Commentaries',
     'Test Anthology', 'TV-MA', 30, 'tv');

CREATE TABLE film_info (title_id VARCHAR, tmdb_id BIGINT, tagline VARCHAR, other_taglines VARCHAR[],
                        overview VARCHAR, studios VARCHAR, genres VARCHAR, fetched DATE);
INSERT INTO film_info VALUES
    ('test_bravo', 9001, 'A test tagline.', ['Another test tagline.'],
     'A fictional overview. It has two sentences.', 'Test Studio One, Test Studio Two', 'Drama, Thriller',
     DATE '2026-12-01'),
    ('test_charlie', 9002, NULL, [], NULL, NULL, 'Comedy', DATE '2026-12-01');

CREATE TABLE worldwide (chart VARCHAR, chart_year INTEGER, rank INTEGER, title VARCHAR, studio VARCHAR,
                        mojo_key VARCHAR, title_id VARCHAR, release_id VARCHAR, worldwide BIGINT, domestic BIGINT,
                        international BIGINT, is_rounded BOOLEAN, captured DATE, capture_url VARCHAR,
                        match_method VARCHAR);
INSERT INTO worldwide VALUES
    ('lifetime', 1995, 1, 'Test Film Delta', NULL, 'tt_delta', 'test_delta', NULL, 5000, 1000, 4000, false,
     DATE '2026-11-15', 'https://web.archive.org/web/1/example.invalid/lifetime', 'imdb_id'),
    ('lifetime', 1996, 2, 'Test Abroad Hit', NULL, 'tt_abroad', NULL, NULL, 3000, NULL, 3000, false,
     DATE '2026-11-15', 'https://web.archive.org/web/1/example.invalid/lifetime', 'unmatched'),
    ('year', 1990, 1, 'Test Film Alpha', 'Fict.', 'testalpha', 'test_alpha', 'rel_alpha', 900, 300, 600, true,
     DATE '2019-09-15', 'https://web.archive.org/web/1/example.invalid/1990', 'legacy_id'),
    ('year', 1990, 2, 'Test Import Picture', 'Imp.', 'testimport', NULL, NULL, 100, NULL, 100, true,
     DATE '2019-09-15', 'https://web.archive.org/web/1/example.invalid/1990', 'unmatched'),
    ('year', 1991, 1, 'Test Film Bravo', 'Imag.', 'testbravo', 'test_bravo', 'rel_bravo', 1000, 400, 600, true,
     DATE '2019-09-16', 'https://web.archive.org/web/1/example.invalid/1991', 'legacy_id'),
    ('year', 1991, 2, 'Test Film Charlie', 'Fict.', 'testcharlie', 'test_charlie', 'rel_charlie', 450, 300, 150,
     true, DATE '2019-09-16', 'https://web.archive.org/web/1/example.invalid/1991', 'legacy_id'),
    ('year', 1995, 1, 'Test Film Delta', NULL, 'gr_delta', 'test_delta', 'rel_delta', 4500, 1000, 3500, false,
     DATE '2026-11-20', 'https://web.archive.org/web/1/example.invalid/1995', 'title_gross'),
    ('year', 1997, 1, 'Test Film Alpha Re-release', NULL, 'gr_alpha2', 'test_alpha', NULL, 200, 50, 150, false,
     DATE '2026-11-20', 'https://web.archive.org/web/1/example.invalid/1997', 'title_gross');

CREATE TABLE trade_lists (publication VARCHAR, list_date DATE, list_title VARCHAR, rank INTEGER, title VARCHAR,
                          company VARCHAR, year INTEGER, amount_usd BIGINT, is_rental BOOLEAN,
                          whole_list BOOLEAN, source VARCHAR, source_url VARCHAR, notes VARCHAR,
                          title_id VARCHAR, wikidata_qid VARCHAR, match_method VARCHAR, film_key VARCHAR);
INSERT INTO trade_lists VALUES
    ('Test Weekly', DATE '1980-01-02', 'All-Time Test Grossers', 1, 'Test Film Echo', 'Fict', 1975, 200, true, true,
     'A fictional citation, p. 1', 'https://example.invalid/p1', NULL, 'test_echo', NULL, 'title_year', 'test_echo'),
    ('Test Weekly', DATE '1980-01-02', 'All-Time Test Grossers', 2, 'Old Test Picture', 'Imag', 1950, 150, true, true,
     'A fictional citation, p. 1', 'https://example.invalid/p1', NULL, NULL, NULL, 'unmatched', 'oldtestpicture'),
    ('Test Weekly', DATE '1980-01-02', 'All-Time Test Grossers', 3, 'Test Film Kilo', 'Fict', 1960, 100, true, true,
     'A fictional citation, p. 2', 'https://example.invalid/p2', 'Year as printed.', 'tt0000099', 'Q99',
     'title_year', 'Q99'),
    ('Test Weekly', DATE '1970-01-07', 'All-Time Test Champs', 1, 'Test Film Echo', 'Fict', 1975, 120, true, false,
     'A fictional citation, p. 9', NULL, NULL, 'test_echo', NULL, 'title_year', 'test_echo'),
    -- two older lists topped by one unmatched film, printed two ways (list_champions.sql)
    ('Test Weekly', DATE '1960-01-06', 'All-Time Test Champs', 1, 'Old Test Picture', 'Imag', 1950, 90, true, false,
     'A fictional citation, p. 7', NULL, NULL, NULL, NULL, 'unmatched', 'oldtestpicture'),
    ('Test Weekly', DATE '1965-01-06', 'All-Time Test Champs', 1, 'The Old Test Picture', 'Imag', 1950, 110, true, false,
     'A fictional citation, p. 8', NULL, NULL, NULL, NULL, 'unmatched', 'oldtestpicture'),
    -- a film typed in from below the top of the older lists (no rank): the same figure twice, then
    -- a lower one as printed, then a re-issue's money (rentals_leaderboard.sql, film_rental_*.sql)
    ('Test Weekly', DATE '1960-01-06', 'All-Time Test Champs', NULL, 'Kilo', 'Fict', 1960, 50, true, false,
     'A fictional citation, p. 70', NULL, 'From below the top.', 'tt0000099', 'Q99', 'same_title', 'Q99'),
    ('Test Weekly', DATE '1965-01-06', 'All-Time Test Champs', NULL, 'Test Film Kilo', 'Fict', 1960, 50, true, false,
     'A fictional citation, p. 80', NULL, 'From below the top.', 'tt0000099', 'Q99', 'title_year', 'Q99'),
    ('Test Weekly', DATE '1970-01-07', 'All-Time Test Champs', NULL, 'Test Film Kilo', 'Fict', 1960, 45, true, false,
     'A fictional citation, p. 90', NULL, 'From below the top.', 'tt0000099', 'Q99', 'title_year', 'Q99');

CREATE TABLE release_cume (release_id VARCHAR, as_of DATE, cume_nominal BIGINT, cume_cpi DOUBLE,
                           cume_admissions DOUBLE);
INSERT INTO release_cume VALUES
    ('rel_alpha', DATE '1990-01-07', 100, 150.0, 50.0),
    ('rel_alpha', DATE '1990-01-14', 300, 450.0, 150.0),
    ('rel_india', DATE '1990-01-07', 60, 90.0, 30.0),
    ('rel_india', DATE '1990-01-14', 55, 82.5, 27.5),
    ('rel_bravo', DATE '1991-01-06', 200, 180.0, 80.0),
    ('rel_bravo', DATE '1991-01-13', 400, 360.0, 160.0),
    ('rel_charlie', DATE '1991-01-06', 50, 45.0, 20.0),
    ('rel_charlie', DATE '1991-01-13', 300, 270.0, 120.0),
    ('rel_delta', DATE '1995-06-04', 1000, 700.0, 250.0);

CREATE TABLE studios (distributor VARCHAR, studio_id VARCHAR, studio VARCHAR, source VARCHAR,
                      source_url VARCHAR);
INSERT INTO studios VALUES
    ('Fictional Pictures', 'fictional-pictures', 'Fictional Pictures', NULL, NULL),
    ('Imaginary Films', 'imaginary-films', 'Imaginary Films', NULL, NULL),
    ('Nowhere Films', 'imaginary-films', 'Imaginary Films', 'A fictional citation, p. 3',
     'https://example.invalid/p3');

CREATE TABLE companies (company_id VARCHAR, name VARCHAR);
INSERT INTO companies VALUES
    ('C1', 'Test Productions One'), ('C2', 'Test Productions Two'), ('C3', NULL),
    ('C4', 'Test Productions Two'), ('C5', 'Test Productions One'), ('C6', 'Test Productions One');

CREATE TABLE title_companies (title_id VARCHAR, company_id VARCHAR);
INSERT INTO title_companies VALUES
    ('test_alpha', 'C1'), ('test_bravo', 'C1'), ('test_bravo', 'C2'), ('test_delta', 'C2'),
    ('test_echo', 'C2'), ('test_foxtrot', 'C3'), ('test_golf', 'C1'), ('test_hotel', 'C4'),
    ('test_golf', 'C5'), ('test_golf', 'C6');

CREATE TABLE genres (genre_id VARCHAR, name VARCHAR);
INSERT INTO genres VALUES
    ('G1', 'Test Comedy'), ('G2', 'Test Drama'), ('G3', NULL), ('G4', 'Test Western');

CREATE TABLE title_genres (title_id VARCHAR, genre_id VARCHAR);
INSERT INTO title_genres VALUES
    ('test_alpha', 'G1'), ('test_bravo', 'G1'), ('test_bravo', 'G2'), ('test_delta', 'G2'),
    ('test_echo', 'G2'), ('test_foxtrot', 'G3'), ('test_golf', 'G4');

CREATE TABLE franchises (franchise_id VARCHAR, name VARCHAR, also VARCHAR);
INSERT INTO franchises VALUES
    ('F1', 'Test Saga', 'F9'), ('F2', 'Test Duology', NULL), ('F3', 'Test Saga', NULL), ('F4', NULL, NULL),
    ('F5', 'Test Saga', NULL);

CREATE TABLE title_franchises (title_id VARCHAR, franchise_id VARCHAR);
INSERT INTO title_franchises VALUES
    ('test_echo', 'F1'), ('test_alpha', 'F1'), ('test_delta', 'F1'), ('test_alpha', 'F2'), ('test_bravo', 'F2'),
    ('test_charlie', 'F4'), ('test_foxtrot', 'F4'), ('test_golf', 'F3'), ('test_hotel', 'F3'), ('test_golf', 'F5'),
    ('test_hotel', 'F5');

-- No daily grosses here (the record charts' fixture has them): the table as an empty build has it.
CREATE TABLE daily (release_id VARCHAR, day DATE, day_num INTEGER, gross BIGINT, theaters INTEGER, to_date BIGINT,
                    rank INTEGER, is_estimate BOOLEAN, label VARCHAR, source VARCHAR, capture_url VARCHAR);

-- weekly #1s (weekly_ones.sql): Echo two weeks running, a week with no #1, Echo again, then an unmatched film
CREATE TABLE weekly_ones (publication VARCHAR, issue_date DATE, chart_title VARCHAR, title VARCHAR, company VARCHAR,
                          headline VARCHAR, page INTEGER, source VARCHAR, source_url VARCHAR, notes VARCHAR,
                          title_id VARCHAR, wikidata_qid VARCHAR, match_method VARCHAR, film_key VARCHAR);
INSERT INTO weekly_ones VALUES
    ('Test Weekly', DATE '1975-01-01', 'Test Survey', 'Test Film Echo', 'Fict', '''Echo'' No. 1', 3,
     'A fictional citation, p. 3', 'https://example.invalid/w1', NULL, 'test_echo', NULL, 'title_year', 'test_echo'),
    ('Test Weekly', DATE '1975-01-08', 'Test Survey', 'Test Film Echo', 'Fict', '''Echo'' Still 1st', 5,
     'A fictional citation, p. 5', 'https://example.invalid/w2', NULL, 'test_echo', NULL, 'title_year', 'test_echo'),
    ('Test Weekly', DATE '1975-01-15', 'Test Survey', NULL, NULL, 'No Champ', 3,
     'A fictional citation, p. 3', 'https://example.invalid/w3', 'The survey names no #1.', NULL, NULL, NULL, NULL),
    ('Test Weekly', DATE '1975-01-22', 'Test Survey', 'Test Film Echo', 'Fict', '''Echo'' Back On Top', 3,
     'A fictional citation, p. 3', 'https://example.invalid/w4', NULL, 'test_echo', NULL, 'title_year', 'test_echo'),
    ('Test Weekly', DATE '1976-01-07', 'Test Survey', 'Old Test Picture', 'Imag', '''Old'' Leads', 7,
     'A fictional citation, p. 7', 'https://example.invalid/w5', 'Reissue.', NULL, NULL, 'unmatched', 'oldtestpicture');
