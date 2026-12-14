import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { NOTES_WIDTH } from './pages/About'
import { SOURCES } from './sources'

// The pages run the real shared SQL, on the synthetic fixture (src/queries/testdata/fixture.sql),
// through DuckDB-WASM's Node build instead of the browser's lazy loader.
vi.mock('./db/store', async () => {
  const { runFixture } = await import('./test/fixtureDb')
  const idle = { busy: false, done: 0, total: 0, pending: [], tableBytes: 0 }
  return {
    run: runFixture,
    prefetch: () => {},
    ensure: async () => {},
    getManifest: async () => null,
    getProgress: () => idle,
    subscribeProgress: () => () => {},
    ENGINE_TASK: 'the database engine',
  }
})
// uPlot needs a real canvas; jsdom has none.
vi.mock('./components/RankChart', () => ({ default: () => <div data-testid="rank-chart" /> }))
vi.mock('./components/ShowdownChart', () => ({ default: () => <div data-testid="showdown-chart" /> }))
vi.mock('./components/RecordChart', () => ({ default: () => <div data-testid="record-chart" /> }))

const TIMEOUT = { timeout: 20_000 }

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <App />
    </MemoryRouter>,
  )
}

/** The address the app ends up at, written out where a test can read it. */
function Address() {
  const { pathname, search } = useLocation()
  return <output data-testid="address">{pathname + search}</output>
}

function renderWithAddress(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <App />
      <Address />
    </MemoryRouter>,
  )
}

/** The address's path and its parameters, once `ready` holds for them. */
async function addressWhen(ready: (path: string, params: URLSearchParams) => boolean) {
  let path = ''
  let params = new URLSearchParams()
  await waitFor(() => {
    const [p, q = ''] = screen.getByTestId('address').textContent!.split('?')
    path = p!
    params = new URLSearchParams(q)
    expect(ready(path, params)).toBe(true)
  }, TIMEOUT)
  return { path, params }
}

const bodyRows = (table: HTMLElement) => within(table.querySelector('tbody')!).getAllByRole('row')
const cells = (row: HTMLElement) => [...row.querySelectorAll('th, td')].map((c) => c.textContent)

describe('Home', () => {
  it('shows the welcome, the all-time top 10 and a weekend from the past', async () => {
    renderAt('/')
    expect(screen.getByRole('heading', { level: 1, name: 'Welcome to BoxOfficeBozo' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Search films and people' })).toBeInTheDocument()
    const top = await screen.findByRole('table', { name: /All-time top 10 as of Sun Jun 4 1995/ }, TIMEOUT)
    expect(bodyRows(top).map((r) => cells(r).slice(0, 2))).toEqual([
      ['1', 'Test Film Delta'],
      ['2', 'Test Film Bravo'],
      ['3', 'Test Film Alpha'],
      ['3', 'Test Film Charlie'],
      ['5', 'Test Film Echo‡ (includes pre-1982 film rentals, not gross)'],
      ['6', 'Test Film Foxtrot'],
    ])
    expect(await screen.findByRole('table', { name: 'Weekend ending Sun Jun 4 1995' }, TIMEOUT)).toBeInTheDocument()
    expect(screen.getByRole('contentinfo')).toHaveTextContent('Last updated:')
  })

  it('lists every section in the directory, each with its picture', () => {
    renderAt('/')
    const dir = screen.getByRole('navigation', { name: 'Directory' })
    const sections = within(dir)
      .getAllByRole('listitem')
      .map((li) => li.querySelector('.dir-main')?.textContent)
    expect(sections).toEqual([
      'All-time leaderboard',
      'Every all-time #1',
      'Films A to Z',
      'People',
      'Weekend charts',
      'Worldwide box office',
      'Old leaderboards',
      'Old all-time lists',
      'The Box Office Game',
      'About the data',
    ])
    for (const li of within(dir).getAllByRole('listitem')) expect(li.querySelector('.dir-pic img')).not.toBeNull()
    expect(within(dir).queryByRole('link', { name: /Showdown|Blank Check|quiz/ })).toBeNull()
    expect(within(dir).getByRole('link', { name: /^1955/ })).toHaveAttribute(
      'href',
      '/lists?paper=Variety&date=1955-01-05',
    )
    expect(within(dir).getByRole('link', { name: 'Latest weekend' })).toHaveAttribute('href', '/game')
  })
})

describe('Leaderboard', () => {
  it('ranks on the date, compares with a year before and links the other measures', async () => {
    renderAt('/leaderboard?date=1991-01-13')
    const table = await screen.findByRole('table', { name: /All-time leaderboard as of Sun Jan 13 1991/ }, TIMEOUT)
    const rows = bodyRows(table).map((r) => cells(r).slice(0, 3))
    expect(rows).toEqual([
      ['1', 'NEW on the list', 'Test Film Bravo'],
      ['2', '–no change', 'Test Film Alpha'],
      ['2', 'NEW on the list', 'Test Film Charlie'],
      ['4', '▼3 places down', 'Test Film Echo‡ (includes pre-1982 film rentals, not gross)'],
    ])
    const measures = screen.getByRole('navigation', { name: 'Measure' })
    expect(within(measures).getByRole('link', { name: 'Est. tickets' })).toHaveAttribute('href', '/leaderboard?date=1991-01-13&m=admissions')
    // the table's column headers sort by the other measures too
    expect(within(table).getByRole('link', { name: 'Est. tickets' })).toHaveAttribute('href', '/leaderboard?date=1991-01-13&m=admissions')
    expect(screen.getByText(/Includes a pre-1982 total of film rentals/)).toBeInTheDocument()
    const switcher = screen.getByRole('navigation', { name: 'Film rentals' })
    expect(within(switcher).getByText('Count them')).toHaveAttribute('aria-current', 'true')
    expect(within(switcher).getByRole('link', { name: 'Leave them out' })).toHaveAttribute('href', '/leaderboard?date=1991-01-13&rentals=out')
  })

  it('can leave out the films whose totals include film rentals, and says so', async () => {
    renderAt('/leaderboard?date=1991-01-13&rentals=out')
    const table = await screen.findByRole('table', { name: /, leaving out totals that include film rentals/ }, TIMEOUT)
    // Echo is out, here and on the date it's compared with, so Alpha was 1st then
    expect(bodyRows(table).map((r) => cells(r).slice(0, 3))).toEqual([
      ['1', 'NEW on the list', 'Test Film Bravo'],
      ['2', '▼1 places down', 'Test Film Alpha'],
      ['2', 'NEW on the list', 'Test Film Charlie'],
    ])
    expect(screen.getByText(/Leaving out 1 film whose total includes film rentals from before 1982/)).toBeInTheDocument()
    // the note's link and the switch's
    for (const a of screen.getAllByRole('link', { name: 'Count them' })) expect(a).toHaveAttribute('href', '/leaderboard?date=1991-01-13')
    const switcher = screen.getByRole('navigation', { name: 'Film rentals' })
    expect(within(switcher).getByText('Leave them out')).toHaveAttribute('aria-current', 'true')
    expect(within(switcher).getByRole('link', { name: 'Count them' })).toHaveAttribute('href', '/leaderboard?date=1991-01-13')
    expect(screen.queryByText(/Includes a pre-1982 total of film rentals/)).toBeNull()
  })

  it('ranks film rentals from the old lists before 1982', async () => {
    renderAt('/leaderboard?date=1970-06-01')
    const table = await screen.findByRole('table', { name: /All-time list by film rentals as of Mon Jun 1 1970/ }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', 'NEW on the list', 'Test Film Echo‡ (film rentals, not gross)', '1975', '$120', 'Test Weekly, Jan 7 1970'],
      ['2', '▼1 places down', 'The Old Test Picture‡ (film rentals, not gross)', '1950', '$110', 'Test Weekly, Jan 6 1965'],
      ['3', '▼1 places down', 'Test Film Kilo‡ (film rentals, not gross)', '1960', '$45', 'Test Weekly, Jan 7 1970'],
    ])
    expect(within(table).getByRole('link', { name: 'Test Film Echo' })).toHaveAttribute('href', '/film/test_echo')
    expect(within(table).getByRole('link', { name: 'Test Weekly, Jan 6 1965' })).toHaveAttribute(
      'href',
      '/lists?paper=Test%20Weekly&date=1965-01-06',
    )
    expect(screen.getByText(/before 1982 we only have rentals/)).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Measure' })).toBeNull()
    expect(screen.getByText(/as printed in Variety’s all-time lists, not box office gross/)).toBeInTheDocument()
  })

  it('goes back no further than the first list', async () => {
    renderAt('/leaderboard?date=1930-01-01')
    expect(await screen.findByRole('heading', { name: /Top films by film rentals, as of Wed Jan 5 1949/ }, TIMEOUT)).toBeInTheDocument()
    expect(await screen.findByText(/Variety’s first all-time list we have is from Wed Jan 5 1949/, {}, TIMEOUT)).toBeInTheDocument()
  })
})

describe('Every #1', () => {
  it('lists each all-time #1, when it took over and for how long', async () => {
    renderAt('/champions')
    const table = await screen.findByRole('table', { name: /Every all-time #1 by box office gross/ }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r).slice(0, 5))).toEqual([
      ['Jan 1 1982', 'Test Film Echo‡ (includes pre-1982 film rentals, not gross)', '1975', '$250', 'first #1 here'],
      ['Jan 14 1990', 'Test Film Alpha', '1990', '$300', 'Test Film Echo'],
      ['Jan 13 1991', 'Test Film Bravo', '1991', '$400', 'Test Film Alpha'],
      ['Jun 4 1995', 'Test Film Delta', '1995', '$1,000', 'Test Film Bravo'],
    ])
    expect(bodyRows(table).map((r) => cells(r)[5])).toEqual(['8 years', '12 months', '4 years, 5 months', '0 days so far'])
    expect(within(table).getByRole('link', { name: 'Jan 14 1990' })).toHaveAttribute('href', '/leaderboard?date=1990-01-14')
    expect(screen.getByText(/changed hands/)).toHaveTextContent('The top spot changed hands 3 times after Fri Jan 1 1982.')
    expect(await screen.findByTestId('record-chart', {}, TIMEOUT)).toBeInTheDocument()
  })

  it('shows the #1 of the trade papers’ lists before 1982, as rentals', async () => {
    renderAt('/champions')
    const table = await screen.findByRole('table', { name: /The #1 film on Variety’s all-time lists/ }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['Test Weekly, Jan 6 1960', 'Old Test Picture', '1950', '$90', 'first list here', '1960 to 1965 (2 lists)'],
      ['Test Weekly, Jan 7 1970', 'Test Film Echo', '1975', '$120', 'The Old Test Picture', '1970 to 1980 (2 lists)'],
    ])
    expect(within(table).getByRole('columnheader', { name: 'Rentals then' })).toBeInTheDocument()
    expect(within(table).getByRole('link', { name: 'Test Weekly, Jan 7 1970' })).toHaveAttribute(
      'href',
      '/lists?paper=Test%20Weekly&date=1970-01-07',
    )
    expect(within(table).getByRole('link', { name: 'Test Film Echo' })).toHaveAttribute('href', '/film/test_echo')
    expect(screen.getByText(/Rentals, not grosses/)).toBeInTheDocument()
  })

  it('leaves the lists out with another measure or years set', async () => {
    renderAt('/champions?m=admissions')
    await screen.findByRole('table', { name: /Every all-time #1 by estimated tickets sold/ }, TIMEOUT)
    expect(screen.queryByRole('table', { name: /Variety’s all-time lists/ })).toBeNull()
    expect(screen.getByText(/Variety's lists from before 1982 show/)).toBeInTheDocument()
  })

  it('keeps the measure and years in its links', async () => {
    renderAt('/champions?m=admissions&from=1990')
    const table = await screen.findByRole('table', { name: /Every all-time #1 by estimated tickets sold, films released 1990 or later/ }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r).slice(0, 2))).toEqual([
      ['Jan 7 1990', 'Test Film Alpha'],
      ['Jan 13 1991', 'Test Film Bravo'],
      ['Jun 4 1995', 'Test Film Delta'],
    ])
    expect(within(table).getByRole('link', { name: 'Jan 13 1991' })).toHaveAttribute(
      'href',
      '/leaderboard?m=admissions&from=1990&date=1991-01-13',
    )
  })
})

describe('Film page', () => {
  it('shows the facts, the rank on the date with its neighbours, and every weekend', async () => {
    renderAt('/film/test_alpha?date=1991-01-13')
    expect(await screen.findByRole('heading', { level: 1, name: 'Test Film Alpha (1990)' }, TIMEOUT)).toBeInTheDocument()
    expect(await screen.findByText(/ranked/, { selector: 'p' }, TIMEOUT)).toHaveTextContent(
      'On Sun Jan 13 1991, Test Film Alpha ranked 2nd of all time by box office gross in the dollars of the day, with $300.',
    )
    const slice = await screen.findByRole('table', { name: /The all-time list around this film/ }, TIMEOUT)
    const current = bodyRows(slice).find((r) => r.getAttribute('aria-current') === 'true')!
    expect(cells(current)).toEqual(['2', 'Test Film Alpha', '1990', '$300'])
    const weekends = await screen.findByRole('table', { name: 'Every weekend chart the film appeared on' }, TIMEOUT)
    expect(bodyRows(weekends).map((r) => cells(r))).toEqual([
      ['Jan 7 1990', '1', '$100', '–', '10', '$100', '1'],
      ['Jan 14 1990', '1', '$200', '+100.0%', '12', '$300', '2'],
    ])
    expect(screen.getByTestId('rank-chart')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Test Director One' })).toHaveAttribute('href', '/person/P1')
  })

  it('ranks it by rentals before 1982 and shows how its total grew', async () => {
    renderAt('/film/test_echo?date=1975-01-01')
    expect(await screen.findByText(/by film rentals/, { selector: 'p' }, TIMEOUT)).toHaveTextContent(
      'On Wed Jan 1 1975, Test Film Echo ranked 1st of all time by film rentals, with $120‡ (film rentals, not gross), ' +
        'as printed in Test Weekly’s list of Jan 7 1970. Rentals are the studio’s share of the box office, not gross.',
    )
    const slice = await screen.findByRole('table', { name: /The all-time list around this film, by film rentals/ }, TIMEOUT)
    expect(bodyRows(slice).map((r) => cells(r)[1])).toEqual([
      'Test Film Echo‡ (film rentals, not gross)',
      'The Old Test Picture‡ (film rentals, not gross)',
      'Test Film Kilo‡ (film rentals, not gross)',
    ])
    expect(bodyRows(slice)[0]).toHaveAttribute('aria-current', 'true')
    const steps = await screen.findByRole('table', { name: /each all-time list that printed a new one/ }, TIMEOUT)
    expect(bodyRows(steps).map((r) => cells(r))).toEqual([
      ['Test Weekly, Jan 7 1970', '1', '$120‡ (film rentals, not gross)', 'first list we have'],
      ['Test Weekly, Jan 2 1980', '1', '$200‡ (film rentals, not gross)', '+$80'],
    ])
    expect(screen.getByRole('link', { name: 'First on Variety’s list' })).toHaveAttribute('href', '/film/test_echo?date=1970-01-07')
    expect(screen.queryByRole('table', { name: /each record chart/ })).toBeNull()
  })

  it('says when a film was not on the lists yet', async () => {
    renderAt('/film/test_echo?date=1965-06-01')
    expect(await screen.findByText(/wasn’t on Variety’s all-time list yet/, { selector: 'p' }, TIMEOUT)).toHaveTextContent(
      'On Tue Jun 1 1965, Test Film Echo wasn’t on Variety’s all-time list yet (the first list we have it on is Jan 7 1970).',
    )
  })

  it('stars the actors in its Wikipedia Starring list', async () => {
    renderAt('/film/test_bravo')
    const row = await screen.findByRole('row', { name: /^Starring/ }, TIMEOUT)
    await waitFor(() => expect(cells(row)).toEqual(['Starring', 'Test Actor Eleven']), TIMEOUT) // Ten is billed 5th, not on the list
  })

  it('stars its top billed when it has no Starring list', async () => {
    renderAt('/film/test_charlie')
    const row = await screen.findByRole('row', { name: /^Starring/ }, TIMEOUT)
    await waitFor(() => expect(cells(row)).toEqual(['Starring', 'Test Actor Twelve']), TIMEOUT) // Thirteen has no billing
  })

  it('says when a film is not in the data', async () => {
    renderAt('/film/no_such_title')
    expect(await screen.findByRole('heading', { level: 1, name: 'Film not found' }, TIMEOUT)).toBeInTheDocument()
  })
})

describe('Genres', () => {
  it('ranks the genres on the date, a film counting for each of its genres', async () => {
    renderAt('/genres?date=1995-06-04')
    const table = await screen.findByRole('table', { name: /^Top genres as of Sun Jun 4 1995/ }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', 'Test Drama', '3', '$1,650'],
      ['2', 'Test Comedy', '2', '$700'],
      ['3', 'G3', '1', '$120'],
    ])
    expect(within(table).getByRole('link', { name: 'Test Drama' })).toHaveAttribute('href', '/genre/G2')
  })

  it('gives a genre its rank on the date and its films, biggest first', async () => {
    renderAt('/genre/G2?date=1995-06-04')
    expect(await screen.findByRole('heading', { level: 1, name: 'Test Drama' }, TIMEOUT)).toBeInTheDocument()
    const total = await screen.findByRole('table', { name: /The genre’s total/ }, TIMEOUT)
    await waitFor(() => expect(cells(bodyRows(total)[0]!)).toEqual(['3', '$1,650', '1st of 3 genres on Sun Jun 4 1995 (list)']), TIMEOUT)
    const films = await screen.findByRole('table', { name: /The genre’s films/ }, TIMEOUT)
    expect(bodyRows(films).map((r) => cells(r)[1])).toEqual(['Test Film Delta', 'Test Film Bravo', 'Test Film Echo‡ (includes pre-1982 film rentals, not gross)'])
  })

  it('links a film’s genres from its page', async () => {
    renderAt('/film/test_bravo')
    const row = await screen.findByRole('row', { name: /^Genre/ }, TIMEOUT)
    await waitFor(() => expect(cells(row)).toEqual(['Genres', 'Test Comedy, Test Drama']), TIMEOUT)
    expect(within(row).getByRole('link', { name: 'Test Comedy' })).toHaveAttribute('href', '/genre/G1')
  })

  it('says when a genre is not in the data', async () => {
    renderAt('/genre/G9')
    expect(await screen.findByRole('heading', { level: 1, name: 'Genre not found' }, TIMEOUT)).toBeInTheDocument()
  })
})

describe('Showdown', () => {
  it('starts with some match-ups and a film picker', () => {
    renderAt('/showdown')
    expect(screen.getByRole('heading', { level: 1, name: 'Showdown: films side by side' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Pick a film' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Barbie vs Oppenheimer' })).toHaveAttribute('href', '/showdown?f=tt1517268,tt15398776')
  })

  it('sets films side by side, week by week, and adds one from the picker', async () => {
    const user = userEvent.setup()
    renderAt('/showdown?f=test_bravo,nope,test_alpha')
    const table = await screen.findByRole('table', { name: /running total by week/ }, TIMEOUT)
    expect(cells(table.querySelector('thead tr')!)).toEqual(['Week', 'Test Film Bravo', 'Test Film Alpha'])
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['Week 1 (opening)', '$200', '$100'],
      ['Week 2', '$400', '$300'],
      ['Total, every run', '$400', '$300'],
    ])
    expect(await screen.findByTestId('showdown-chart', {}, TIMEOUT)).toBeInTheDocument()
    expect(screen.getByText(/no weekend charts here/)).toHaveTextContent("One film has no weekend charts here (nope), so it isn't shown.")
    expect(screen.getByRole('link', { name: 'Take Test Film Bravo out' })).toHaveAttribute('href', '/showdown?f=nope%2Ctest_alpha')

    await user.type(screen.getByRole('combobox', { name: 'Add a film' }), 'delta')
    await screen.findByRole('option', { name: /Test Film Delta/ }, TIMEOUT)
    await user.keyboard('{Enter}')
    await waitFor(() => expect(cells(screen.getByRole('table', { name: /running total by week/ }).querySelector('thead tr')!)).toEqual(['Week', 'Test Film Bravo', 'Test Film Alpha', 'Test Film Delta']), TIMEOUT)
  })

  it('lines films up by calendar date, each total as of every date one of them charted', async () => {
    renderAt('/showdown?f=test_alpha,test_charlie&by=date')
    const table = await screen.findByRole('table', { name: /running total on each date/ }, TIMEOUT)
    expect(cells(table.querySelector('thead tr')!)).toEqual(['Weekend', 'Test Film Alpha', 'Test Film Charlie'])
    // a dash before a film's first chart; after its last, it keeps its total
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['Jan 7 1990', '$100', '–'],
      ['Jan 14 1990', '$300', '–'],
      ['Jan 6 1991', '$300', '$50'],
      ['Jan 13 1991', '$300', '$300'],
      ['Total, every run', '$300', '$300'],
    ])
    expect(within(table).getByRole('link', { name: 'Jan 6 1991' })).toHaveAttribute('href', '/weekend?date=1991-01-06')
    expect(screen.getByRole('heading', { level: 2, name: 'Nominal $, the first 52 weeks, by date' })).toBeInTheDocument()
    expect(await screen.findByTestId('showdown-chart', {}, TIMEOUT)).toBeInTheDocument()
    // the switch keeps the films, the measure and the weeks
    const lineUp = screen.getByRole('navigation', { name: 'Line up by' })
    expect(within(lineUp).getByText('Date')).toHaveAttribute('aria-current', 'true')
    expect(within(lineUp).getByRole('link', { name: 'Week' })).toHaveAttribute('href', '/showdown?f=test_alpha%2Ctest_charlie')
    expect(screen.getByRole('navigation', { name: 'Measure' })).toContainElement(
      screen.getByRole('link', { name: 'Est. tickets' }),
    )
    expect(screen.getByRole('link', { name: 'Est. tickets' })).toHaveAttribute('href', '/showdown?f=test_alpha%2Ctest_charlie&by=date&m=admissions')
  })

  it('links the date switch from the week view', async () => {
    renderAt('/showdown?f=test_alpha&m=admissions')
    await screen.findByRole('table', { name: /running total by week/ }, TIMEOUT)
    const lineUp = screen.getByRole('navigation', { name: 'Line up by' })
    expect(within(lineUp).getByText('Week')).toHaveAttribute('aria-current', 'true')
    expect(within(lineUp).getByRole('link', { name: 'Date' })).toHaveAttribute('href', '/showdown?f=test_alpha&m=admissions&by=date')
  })
})

describe('Person page', () => {
  it('ranks the career total on the date and marks credits that do not count', async () => {
    renderAt('/person/P10?date=1995-06-04')
    expect(await screen.findByRole('heading', { level: 1, name: 'Test Actor Ten' }, TIMEOUT)).toBeInTheDocument()
    const career = await screen.findByRole('table', { name: /Career totals/ }, TIMEOUT)
    await waitFor(() => expect(cells(bodyRows(career)[0]!)[3]).toMatch(/^1st of 3 actors on Sun Jun 4 1995/), TIMEOUT)
    expect(cells(bodyRows(career)[0]!).slice(0, 3)).toEqual(['Actor (starring roles)', '2', '$1,300'])
    const films = await screen.findByRole('table', { name: /^Films, with each film/ }, TIMEOUT)
    expect(bodyRows(films).map((r) => cells(r))).toEqual([
      ['1990', 'Test Film Alpha', 'Actor, billed 1st', '$300', '3'],
      ['1991', 'Test Film Bravo', 'Actor, billed 5th (not counted)', '$400', '2'],
      ['1995', 'Test Film Delta', 'Actor, billed 6th', '$1,000', '1'],
    ])
  })
})

describe('Weekend chart', () => {
  it('snaps back to the weekend, with last week and the change', async () => {
    renderAt('/weekend?date=1991-01-16')
    expect(await screen.findByRole('heading', { level: 1, name: 'Weekend box office: Sun Jan 13 1991' }, TIMEOUT)).toBeInTheDocument()
    const table = screen.getByRole('table', { name: /Weekend box office chart/ })
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', '2', 'Test Film Charlie', 'Fictional Pictures', '$250', '+400.0%', '25', '$300', '2'],
      ['2', '1', 'Test Film Bravo', 'Imaginary Films', '$200', '0.0%', '20', '$400', '2'],
    ])
    expect(screen.getByRole('link', { name: '‹ Previous weekend' })).toHaveAttribute('href', '/weekend?date=1991-01-06')
    expect(screen.getByRole('link', { name: 'Next weekend ›' })).toHaveAttribute('href', '/weekend?date=1995-06-04')
  })
})

describe('Day chart', () => {
  // The day chart reads src/queries/testdata/daily_fixture.sql (test/fixtureDb.ts).
  it('ranks the day, with yesterday, last week and the days either side', async () => {
    renderAt('/day?date=2003-05-02')
    expect(await screen.findByRole('heading', { level: 1, name: 'Daily box office: Fri May 2 2003' }, TIMEOUT)).toBeInTheDocument()
    const table = screen.getByRole('table', { name: /Daily box office chart/ })
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', 'NEW!', 'Test Day Alpha', 'Fictional Pictures', '$20,000,000', '–', '–', '3,500', '$20,000,000', '1'],
      ['2', '1', 'Test Day Bravo', 'Nowhere Films', '$5,000,000', '+233.3%', '-50.0%', '3,100', '$43,000,000', '8'],
      ['2', 'NEW!', 'Test Day Charlie', 'Fictional Pictures', '$5,000,000', '–', '–', '1,000', '$5,000,000', '1'],
    ])
    expect(within(table).getByRole('link', { name: 'Test Day Bravo' })).toHaveAttribute('href', '/film/day_bravo')
    expect(screen.getByRole('link', { name: '‹ Previous day' })).toHaveAttribute('href', '/day?date=2003-05-01')
    expect(screen.getByRole('link', { name: 'Next day ›' })).toHaveAttribute('href', '/day?date=2003-05-03')
    expect(screen.getByRole('link', { name: 'A week earlier' })).toHaveAttribute('href', '/day?date=2003-04-25')
    expect(screen.getByRole('link', { name: 'The weekend' })).toHaveAttribute('href', '/weekend?date=2003-05-04')
    expect(screen.getByText(/the Daily tab of its page on the old Box Office Mojo site/)).toBeInTheDocument()
  })

  it('snaps to the day before that has figures, in the address too, and names its holiday', async () => {
    renderWithAddress('/day?date=2003-05-10')
    expect((await addressWhen((_p, q) => q.get('date') === '2003-05-04')).path).toBe('/day')
    expect(await screen.findByRole('heading', { level: 2, name: /^Sun May 4 2003 ?\(Test Day Off\)$/ }, TIMEOUT)).toBeInTheDocument()
    const table = screen.getByRole('table', { name: /Daily box office chart/ })
    expect(bodyRows(table).map((r) => cells(r).slice(0, 5))).toEqual([
      ['1', '1', 'Test Day Alpha', 'Fictional Pictures', '$15,000,000e (estimate)'],
      ['2', '–', 'Test Day Charlie', 'Fictional Pictures', '$1,000,000'],
    ])
    expect(screen.getByText(/still marked the day’s figure as an estimate/)).toBeInTheDocument()
  })

  it('opens on the latest full day with no date, and says the days after it have fewer films', async () => {
    renderWithAddress('/day')
    expect((await addressWhen((_p, q) => q.get('date') === '2010-08-27')).path).toBe('/day')
    expect(await screen.findByText(/This is the latest full day/, {}, TIMEOUT)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Aug 28 2010' })).toHaveAttribute('href', '/day?date=2010-08-28')
    const table = screen.getByRole('table', { name: /Daily box office chart/ })
    expect(bodyRows(table).map((r) => cells(r)[2])).toEqual(['Test Day Charlie Again', 'Test Day Delta'])
  })

  it('says a day after the latest full day has fewer films', async () => {
    renderAt('/day?date=2010-08-28')
    expect(await screen.findByText(/This day has fewer films so far/, {}, TIMEOUT)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Aug 27 2010' })).toHaveAttribute('href', '/day?date=2010-08-27')
  })

  it('leaves the days off a weekend chart from before 2002', async () => {
    const old = renderAt('/weekend?date=1991-01-13')
    await screen.findByRole('table', { name: /Weekend box office chart/ }, TIMEOUT)
    expect(screen.queryByText('Days:')).toBeNull()
    old.unmount()
  })
})

describe('Blank Check mode', () => {
  it('lists the covered films by feed, newest first, with no game column', async () => {
    renderAt('/blankcheck')
    const main = await screen.findByRole('table', { name: /Blank Check main feed/ }, TIMEOUT)
    expect(bodyRows(main).map((r) => cells(r).slice(0, 5))).toEqual([
      ['BC 103', 'Test Film Delta', '1995', 'Test Miniseries', '–'],
      ['BC 102', 'Test Film Charlie', '1991', 'Test Miniseries', 'Jan 6 1991 at #2'],
      ['BC 101', 'Test Film Alpha', '1990', 'Test Miniseries', 'Jan 7 1990 at #1'],
    ])
    expect(within(main).queryByRole('columnheader', { name: 'Game' })).toBeNull()
    expect(within(main).queryByRole('link', { name: 'Play' })).toBeNull()
    const patreon = screen.getByRole('table', { name: /Blank Check Patreon/ })
    expect(bodyRows(patreon).map((r) => cells(r).slice(0, 2))).toEqual([
      ['SF050', 'Test Film Charlie'],
      ['SF025', 'A Test TV Episode (Test Anthology)'],
    ])
    expect(screen.getByText(/isn’t affiliated with Blank Check with Griffin & David, its hosts or its wiki/)).toBeInTheDocument()
  })

  it('marks covered films everywhere once ?bc=1 turns it on, and remembers it', async () => {
    const { unmount } = renderAt('/weekend?date=1991-01-13&bc=1')
    const table = await screen.findByRole('table', { name: /Weekend box office chart/ }, TIMEOUT)
    const charlie = bodyRows(table)[0]!
    expect(await within(charlie).findByRole('link', { name: /Blank Check Ep\. 102/ }, TIMEOUT)).toHaveTextContent('BC 102')
    expect(within(charlie).getByRole('link', { name: /Blank Check SF050/ })).toHaveAttribute(
      'href',
      'https://blank-check.fandom.com/wiki/Test_Film_Charlie_Commentary',
    )
    // the game is linked from the film's page, not from its marks
    expect(within(charlie).queryByRole('link', { name: /Box Office Game/ })).toBeNull()
    expect(charlie.querySelector('img')).toBeNull()
    unmount()
    // the mode is remembered
    const later = renderAt('/weekend?date=1995-06-04')
    const chart = await screen.findByRole('table', { name: /Weekend box office chart/ }, TIMEOUT)
    const delta = bodyRows(chart).find((r) => r.textContent?.includes('Test Film Delta'))!
    expect(await within(delta).findByRole('link', { name: /Blank Check Ep\. 103/ }, TIMEOUT)).toBeInTheDocument()
    later.unmount()
    renderAt('/weekend?date=1991-01-13&bc=0')
    await screen.findByRole('table', { name: /Weekend box office chart/ }, TIMEOUT)
    expect(screen.queryByRole('link', { name: /Blank Check Ep\. 102/ })).toBeNull()
  })
})

describe('Worldwide', () => {
  it('ranks all time by the lifetime chart, else the yearly charts added up', async () => {
    renderAt('/worldwide')
    const table = await screen.findByRole('table', { name: 'Worldwide box office, all time' }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r).slice(0, 4))).toEqual([
      ['1', 'Test Film Delta', '1995', '$5,000'],
      ['2', 'Test Abroad Hit', '1996', '$3,000'],
      ['3', 'Test Film Alpha (2 runs)', '1990', '$1.1k'],
      ['4', 'Test Film Bravo', '1991', '$1.0k'],
      ['5', 'Test Film Charlie', '1991', '$0.5k'],
    ])
    expect(cells(bodyRows(table)[0]!).slice(4)).toEqual(['$1,000', '20.0%', '$4,000', '80.0%'])
    expect(within(table).getByRole('link', { name: 'Test Film Delta' })).toHaveAttribute('href', '/film/test_delta')
    expect(within(table).queryByRole('link', { name: 'Test Abroad Hit' })).toBeNull()
    expect(screen.getByRole('link', { name: '1990' })).toHaveAttribute('href', '/worldwide?year=1990')
  })

  it('shows one year, films that never opened here too', async () => {
    renderAt('/worldwide?year=1990')
    const table = await screen.findByRole('table', { name: 'Worldwide box office, 1990' }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', 'Test Film Alpha', '1990', '$0.9k', '$0.3k', '33.3%', '$0.6k', '66.7%'],
      ['2', 'Test Import Picture', '–', '$0.1k', '–', '–', '$0.1k', '100.0%'],
    ])
    expect(await screen.findByText(/films on Box Office Mojo’s 1990 worldwide chart/, {}, TIMEOUT)).toHaveTextContent(
      '2 films on Box Office Mojo’s 1990 worldwide chart, archived Sep 15 2019. 1 of them are films in our charts',
    )
  })

  it('links every film page to its Box Office Game, if it has one', async () => {
    const { unmount } = renderAt('/film/test_charlie')
    const facts = await screen.findByRole('table', { name: 'Film facts' }, TIMEOUT)
    const row = within(facts).getByRole('rowheader', { name: 'Box Office Game' }).closest('tr')!
    expect(within(row).getByRole('link', { name: 'The top ten the weekend it opened, Jan 6 1991' })).toHaveAttribute(
      'href',
      '/game/test_charlie',
    )
    unmount()
    renderAt('/film/test_delta')
    const delta = await screen.findByRole('table', { name: 'Film facts' }, TIMEOUT)
    expect(within(delta).getByRole('rowheader', { name: 'Box Office Game' }).closest('tr')).toHaveTextContent(
      'none: it has no opening weekend in our charts',
    )
  })

  it('gives a film page its worldwide row', async () => {
    renderAt('/film/test_alpha')
    const facts = await screen.findByRole('table', { name: 'Film facts' }, TIMEOUT)
    const row = within(facts).getByRole('rowheader', { name: 'Worldwide' }).closest('tr')!
    await waitFor(() => expect(row).toHaveTextContent('$0.9k on the 1990 chart'), TIMEOUT)
    expect(row).toHaveTextContent('$200 on the 1997 chart as “Test Film Alpha Re-release”')
    expect(within(row).getByRole('link', { name: '1997 chart' })).toHaveAttribute('href', '/worldwide?year=1997')
  })
})

describe('Box Office Game', () => {
  it('shows the opening weekend with hints, one tagline at a time', async () => {
    const user = userEvent.setup()
    renderAt('/game/test_charlie')
    expect(await screen.findByRole('heading', { level: 1, name: 'Box Office Game: Test Film Charlie (1991)' }, TIMEOUT)).toBeInTheDocument()
    const first = await screen.findByRole('region', { name: 'Number 1' }, TIMEOUT)
    expect(within(first).getByRole('link', { name: 'Test Film Bravo' })).toHaveAttribute('href', '/film/test_bravo')
    expect(within(first).getByRole('row', { name: /^Distributor/ })).toHaveTextContent('Imaginary Films')
    expect(within(first).getByRole('row', { name: /^Starring/ })).toHaveTextContent('Test Actor Eleven')
    const tagline = within(first).getByRole('row', { name: /^Tagline/ })
    expect(tagline).toHaveTextContent('A test tagline. 1 of 2 ›')
    await user.click(within(tagline).getByRole('button', { name: /Tagline 1 of 2/ }))
    expect(tagline).toHaveTextContent('Another test tagline. 2 of 2 ›')
    const story = within(first).getByRole('row', { name: /^Story/ })
    expect(story).toHaveTextContent(/^StoryA fictional overview\. more$/)
    await user.click(within(story).getByRole('button', { name: 'Show the rest of the story' }))
    expect(story).toHaveTextContent('A fictional overview. It has two sentences.')
    const second = screen.getByRole('region', { name: 'Number 2' })
    expect(within(second).getByText('The film this game is for.')).toBeInTheDocument()
    expect(within(second).getByRole('row', { name: /^Genre/ })).toHaveTextContent('Comedy')
  })

  it('shows every title and hint, even from an old play-along link', async () => {
    renderAt('/game/test_charlie?play=1')
    const first = await screen.findByRole('region', { name: 'Number 1' }, TIMEOUT)
    expect(within(first).getByRole('link', { name: 'Test Film Bravo' })).toBeInTheDocument()
    expect(within(first).getAllByRole('row').map((r) => r.querySelector('th')?.textContent)).toEqual([
      'Weekend',
      'Genre',
      'Distributor',
      'Studio',
      'Tagline',
      'Story',
      'Directed by',
      'Starring',
    ])
    expect(screen.queryByText(/play along/)).toBeNull()
    expect(screen.queryByRole('button', { name: /Another hint|Show the title/ })).toBeNull()
  })

  it('plays any weekend without a film, and says when a film has no opening', async () => {
    renderAt('/game?date=1991-01-16')
    expect(await screen.findByRole('heading', { level: 1, name: 'Box Office Game: Jan 13 1991' }, TIMEOUT)).toBeInTheDocument()
    const first = await screen.findByRole('region', { name: 'Number 1' }, TIMEOUT)
    expect(within(first).getByRole('link', { name: 'Test Film Charlie' })).toBeInTheDocument()
    expect(within(first).getByRole('row', { name: /^Weekend/ })).toHaveTextContent('$250 (+400.0%) at 25 theaters, week 2, $300 so far')
    expect(within(first).getByRole('row', { name: /^Last week/ })).toHaveTextContent('#2 with $50')
    expect(screen.getByRole('img', { name: 'TMDB' })).toBeInTheDocument()
  })
})

describe('All-time quiz', () => {
  beforeEach(() => sessionStorage.clear())
  afterEach(() => vi.restoreAllMocks())

  it("fills in the leaderboard's top 5 as films are named, says where a wrong guess stood, and shows the rest at the end", async () => {
    const user = userEvent.setup()
    renderAt('/quiz?date=1995-06-04')
    expect(screen.getByRole('heading', { level: 1, name: 'Name the all-time top 5' })).toBeInTheDocument()
    const table = await screen.findByRole('table', { name: /all-time top 5 as of Sun Jun 4 1995/ }, TIMEOUT)
    const unknown = '?not named yet'
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', unknown, '1995', unknown],
      ['2', unknown, '1991', unknown],
      ['3', unknown, '1990', unknown],
      ['3', unknown, '1991', unknown],
      ['5', unknown, '1975', unknown],
    ])
    expect(screen.getByText('Found 0 of 5. 5 wrong guesses left.')).toBeInTheDocument()

    // each guess is pasted in one go, so the box searches for it alone (typed letter by letter, a
    // slow run could search for part of it first, and Enter waits for the search of the whole)
    const box = screen.getByRole('combobox', { name: 'Your guess' })
    await user.click(box)
    await user.paste('bravo')
    await screen.findByRole('option', { name: /Test Film Bravo/ }, TIMEOUT)
    await user.keyboard('{Enter}')
    expect(await screen.findByText('Test Film Bravo was 2nd.', {}, TIMEOUT)).toBeInTheDocument()
    expect(cells(bodyRows(table)[1]!)).toEqual(['2', 'Test Film Bravo', '1991', '$400'])

    await user.click(box)
    await user.paste('foxtrot')
    await screen.findByRole('option', { name: /Test Film Foxtrot/ }, TIMEOUT)
    await user.keyboard('{Enter}')
    expect(await screen.findByText("Test Film Foxtrot isn't in the top 5.", {}, TIMEOUT)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('link', { name: 'Test Film Foxtrot' }).closest('li')).toHaveTextContent('Test Film Foxtrot (1993) was 6th on that date'), TIMEOUT)
    expect(screen.getByText('Found 1 of 5. 4 wrong guesses left.')).toBeInTheDocument()

    // with several matches and none of them the whole title typed, Enter shows the first before guessing it
    await user.click(box)
    await user.paste('test film')
    await screen.findByRole('option', { name: /Test Film Delta/ }, TIMEOUT)
    await waitFor(() => expect(screen.getAllByRole('option').length).toBeGreaterThan(1), TIMEOUT)
    await user.keyboard('{Enter}')
    expect(screen.getAllByRole('option')[0]).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('Found 1 of 5. 4 wrong guesses left.')).toBeInTheDocument()
    await user.keyboard('{Enter}')
    expect(await screen.findByText('Test Film Delta was 1st.', {}, TIMEOUT)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Hide the years' }))
    expect(cells(bodyRows(table)[2]!)).toEqual(['3', unknown, unknown, unknown])
    await user.click(screen.getByRole('button', { name: 'Give up and show the answers' }))
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', 'Test Film Delta', '1995', '$1,000', 'Got it'],
      ['2', 'Test Film Bravo', '1991', '$400', 'Got it'],
      ['3', 'Test Film Alpha', '1990', '$300', 'Missed'],
      ['3', 'Test Film Charlie', '1991', '$300', 'Missed'],
      ['5', 'Test Film Echo‡ (includes pre-1982 film rentals, not gross)', '1975', '$250', 'Missed'],
    ])
    // the score is announced, as each guess was
    expect(screen.getByText('You named 2 of 5 and gave up.').closest('[role=status]')).not.toBeNull()
    expect(screen.getByRole('link', { name: 'The whole leaderboard for Sun Jun 4 1995 »' })).toHaveAttribute('href', '/leaderboard?date=1995-06-04')
    expect(screen.getByText(/Includes a pre-1982 total of film rentals/)).toBeInTheDocument()
  })

  it('picks a date at random when the link has none, and takes the measure and size from the link', async () => {
    vi.spyOn(Math, 'random').mockReturnValue(0)
    renderWithAddress('/quiz?m=admissions&n=10')
    expect(screen.getByRole('heading', { level: 1, name: 'Name the all-time top 10' })).toBeInTheDocument()
    // the first Sunday of the charts: only Echo's pre-1982 total counts then
    expect(await screen.findByRole('heading', { level: 2, name: 'Top 10 films by tickets sold as of Sun Jan 3 1982' }, TIMEOUT)).toBeInTheDocument()
    expect(screen.getByText('Only one film has a total on this date.')).toBeInTheDocument()
    expect(screen.getByTestId('address')).toHaveTextContent('/quiz?date=1982-01-03&m=admissions&n=10')
    expect(screen.getByRole('link', { name: 'Top 5' })).toHaveAttribute('href', '/quiz?date=1982-01-03&m=admissions')
    expect(screen.getByRole('link', { name: 'Nominal $' })).toHaveAttribute('href', '/quiz?date=1982-01-03&n=10')
  })
})

describe('Weekly #1s', () => {
  it('shows the first year, with runs, a week with no #1 and the films with a page linked', async () => {
    renderAt('/number-ones')
    const table = await screen.findByRole('table', { name: /Each week.s #1 as Variety named it/ }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['Jan 1 1975', 'Test Film Echo', 'Fict', '1', "'Echo' No. 1", '3'],
      ['Jan 8 1975', 'Test Film Echo', 'Fict', '2', "'Echo' Still 1st", '5'],
      ['Jan 15 1975', 'None named1', '', '', 'No Champ', '3'],
      ['Jan 22 1975', 'Test Film Echo', 'Fict', '1', "'Echo' Back On Top", '3'],
    ])
    expect(within(table).getAllByRole('link', { name: 'Test Film Echo' })[0]).toHaveAttribute('href', '/film/test_echo')
    expect(within(table).getByRole('link', { name: '5' })).toHaveAttribute('href', 'https://example.invalid/w2')
    expect(screen.getByText('Jan 15 1975: The survey names no #1.')).toBeInTheDocument()
    const picker = screen.getByRole('navigation', { name: 'Years' })
    expect(picker).toHaveTextContent('1975 | 1976')
    expect(within(picker).getByRole('link', { name: '1976' })).toHaveAttribute('href', '/number-ones?year=1976')
  })

  it('shows another year, and says when a year is missing', async () => {
    renderAt('/number-ones?year=1976')
    const table = await screen.findByRole('table', { name: /Each week.s #1 as Variety named it/ }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r)[1])).toEqual(['Old Test Picture1'])
    expect(within(table).queryByRole('link', { name: 'Old Test Picture' })).toBeNull()
  })

  it('says when there is no such year', async () => {
    renderAt('/number-ones?year=1990')
    expect(await screen.findByText(/We don.t have that year/, {}, TIMEOUT)).toBeInTheDocument()
  })

  it('puts a film\'s weeks at #1 in its facts', async () => {
    renderAt('/film/test_echo')
    const facts = await screen.findByRole('table', { name: 'Film facts' }, TIMEOUT)
    const row = await within(facts).findByRole('row', { name: /Weekly #1/ }, TIMEOUT)
    expect(cells(row)[1]).toBe("3 weeks in Variety\u2019s survey, Jan 1 1975 to Jan 22 1975")
    expect(within(row).getByRole('link')).toHaveAttribute('href', '/number-ones?year=1975')
  })
})

describe('Old all-time lists', () => {
  it('shows the newest list as printed, linking the films with a page', async () => {
    renderAt('/lists')
    const table = await screen.findByRole('table', { name: 'The list as printed, by rank' }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', 'Test Film Echo', 'Fict', '1975', '$200'],
      ['2', 'Old Test Picture', 'Imag', '1950', '$150'],
      ['3', 'Test Film Kilo1', 'Fict', '1960', '$100'],
    ])
    expect(within(table).getByRole('link', { name: 'Test Film Echo' })).toHaveAttribute('href', '/film/test_echo')
    expect(within(table).queryByRole('link', { name: 'Old Test Picture' })).toBeNull()
    expect(screen.getByRole('heading', { level: 2, name: 'Test Weekly, Jan 2 1980: All-Time Test Grossers' })).toBeInTheDocument()
    expect(screen.getByText(/Rentals, not grosses/)).toBeInTheDocument()
    expect(screen.getByText('#3 Test Film Kilo: Year as printed.')).toBeInTheDocument()
    expect(screen.getByText(/Ranks 1 to 2: A fictional citation, p. 1/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Test Weekly, Jan 7 1970' })).toHaveAttribute(
      'href',
      '/lists?paper=Test%20Weekly&date=1970-01-07',
    )
  })

  it('shows an older list', async () => {
    renderAt('/lists?paper=Test%20Weekly&date=1970-01-07')
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Test Weekly, Jan 7 1970: All-Time Test Champs' }, TIMEOUT),
    ).toBeInTheDocument()
    expect(screen.getByText(/Only the top of this list is typed in here: 1 films/)).toBeInTheDocument()
    // the picker gives each list its year, the one shown in bold
    const picker = screen.getByRole('navigation', { name: 'Lists' })
    expect(picker).toHaveTextContent('Test Weekly: 1960 | 1965 | 1970 | 1980')
    expect(within(picker).getByLabelText('Test Weekly, Jan 7 1970')).toHaveAttribute('aria-current', 'true')
    // the newest list's link names it too, so it still points there once a newer list is added
    expect(within(picker).getByRole('link', { name: 'Test Weekly, Jan 2 1980' })).toHaveAttribute('href', '/lists?paper=Test%20Weekly&date=1980-01-02')
  })

  it('puts the films typed in from further down after a gap', async () => {
    renderAt('/lists?paper=Test%20Weekly&date=1970-01-07')
    const table = await screen.findByRole('table', { name: 'The list as printed, by rank' }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([
      ['1', 'Test Film Echo', 'Fict', '1975', '$120'],
      ['…', 'Further down the list: the Disney classics, typed in for their re-release history. The films between are left out.'],
      ['further down', 'Test Film Kilo1', 'Fict', '1960', '$45'],
    ])
    expect(screen.getByText(/1 films, and 1 from further down/)).toBeInTheDocument()
    expect(screen.getByText('Test Film Kilo: From below the top.')).toBeInTheDocument()
    expect(screen.getByText(/Further down: A fictional citation, p. 90/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'leaderboard' })).toHaveAttribute('href', '/leaderboard?date=1970-01-07')
  })

  it('says when there is no list from a date', async () => {
    renderAt('/lists?date=1999-01-03')
    expect(await screen.findByText(/no list from that date/, {}, TIMEOUT)).toBeInTheDocument()
  })

  it('puts the lists a film is on in its facts', async () => {
    renderAt('/film/test_echo')
    const facts = await screen.findByRole('table', { name: 'Film facts' }, TIMEOUT)
    const row = await within(facts).findByRole('row', { name: /Old all-time lists/ }, TIMEOUT)
    expect(cells(row)[1]).toBe(
      // the 1970 list is only its top, so no "of"
      'Test Weekly, Jan 7 1970: #1, $120 in rentals (not gross)Test Weekly, Jan 2 1980: #1 of 3, $200 in rentals (not gross)',
    )
  })
})

describe('Browse and search', () => {
  it('lists films by letter', async () => {
    renderAt('/films?letter=G')
    const table = await screen.findByRole('table', { name: 'Films under G' }, TIMEOUT)
    expect(bodyRows(table).map((r) => cells(r))).toEqual([['The Golf Picture', '1996', '–', 'not charted']])
  })

  it('finds films and people from the box, by keyboard', async () => {
    const user = userEvent.setup()
    renderAt('/about')
    const box = screen.getByRole('combobox', { name: 'Search films and people' })
    await user.type(box, 'director')
    const options = await screen.findAllByRole('option', {}, TIMEOUT)
    expect(options.map((o) => o.textContent)).toEqual([
      'Person Test Director One director of 3 films',
      'Person Test Director Two director of 2 films',
      'Person Test Director Three director of 1 film',
    ])
    await user.keyboard('{ArrowDown}{ArrowDown}')
    expect(box).toHaveAttribute('aria-activedescendant', options[1]!.id)
    await user.keyboard('{Enter}')
    expect(await screen.findByRole('heading', { level: 1, name: 'Test Director Two' }, TIMEOUT)).toBeInTheDocument()
  })

  it('has a full results page', async () => {
    renderAt('/search?q=golf')
    expect(await screen.findByRole('link', { name: 'The Golf Picture' }, TIMEOUT)).toHaveAttribute('href', '/film/test_golf')
  })
})

describe('Data checks', () => {
  it('sums up the checks and lists missing weekends, totals that went down and unmatched releases', async () => {
    renderAt('/about/checks')
    expect(screen.getByRole('heading', { level: 1, name: 'Data checks' })).toBeInTheDocument()
    const summary = await screen.findByRole('table', { name: 'Summary' }, TIMEOUT)
    expect(bodyRows(summary).map((r) => cells(r).slice(0, 2))).toEqual([
      ['Weekend charts', '5'],
      ['Weekends with no chart', '278'],
      ['Charts with Sunday estimates', '1'],
      ['Running totals that went down', '1'],
      ['Releases not matched to a film', '1'],
    ])
    expect(cells(bodyRows(summary)[4]!)[2]).toBe('2.68% of all the gross')
    expect(bodyRows(screen.getByRole('table', { name: 'Weekends with no chart' })).map(cells)).toEqual([
      ['Jan 21 1990', 'Dec 30 1990', '50'],
      ['Jan 20 1991', 'May 28 1995', '228'],
    ])
    const backward = screen.getByRole('table', { name: 'Running totals that went down' })
    expect(bodyRows(backward).map(cells)).toEqual([['Jan 14 1990', 'Unmatched India Picture', '$60', '$55', '$5', 'STAT 695 dataset']])
    expect(within(backward).getByRole('link', { name: 'Jan 14 1990' })).toHaveAttribute('href', '/weekend?date=1990-01-14')
    const unmatched = screen.getByRole('table', { name: 'Releases not matched to a film' })
    expect(bodyRows(unmatched).map(cells)).toEqual([['1', 'Unmatched India Picture', 'Nowhere Films', 'Jan 7 1990', '2', '$55']])
    expect(within(unmatched).getByRole('link', { name: 'Unmatched India Picture' })).toHaveAttribute('href', '/film/bb_india')
  })
})

describe('Permalinks', () => {
  it('writes the latest weekend into the address of a page opened without a date', async () => {
    renderWithAddress('/leaderboard?m=admissions&page=1')
    const { path, params } = await addressWhen((_p, q) => q.has('date'))
    expect(path).toBe('/leaderboard')
    expect(Object.fromEntries(params)).toEqual({ m: 'admissions', page: '1', date: '1995-06-04' })
    await screen.findByRole('table', { name: /All-time leaderboard as of Sun Jun 4 1995/ }, TIMEOUT)
  })

  it('brings a date outside the charts into them, in the address too', async () => {
    const later = renderWithAddress('/people?date=2031-01-05&role=actor')
    expect(Object.fromEntries((await addressWhen((_p, q) => q.get('date') === '1995-06-04')).params)).toEqual({
      date: '1995-06-04',
      role: 'actor',
    })
    later.unmount()
    renderWithAddress('/film/test_alpha?date=1970-01-01')
    expect((await addressWhen((_p, q) => q.get('date') === '1982-01-01')).path).toBe('/film/test_alpha')
  })

  it('names the date in every time-machine link, the latest too', async () => {
    renderAt('/leaderboard?date=1991-01-13&m=cpi')
    await screen.findByRole('table', { name: /All-time leaderboard as of Sun Jan 13 1991/ }, TIMEOUT)
    expect(screen.getByRole('link', { name: /^Latest ?weekend$/ })).toHaveAttribute('href', '/leaderboard?date=1995-06-04&m=cpi')
    expect(screen.getByRole('link', { name: /^1 yr » ?later$/ })).toHaveAttribute('href', '/leaderboard?date=1992-01-13&m=cpi')
  })

  it('writes the weekend shown into the weekend chart’s and the game’s address', async () => {
    const latest = renderWithAddress('/weekend')
    expect((await addressWhen((_p, q) => q.has('date'))).params.get('date')).toBe('1995-06-04')
    latest.unmount()
    // any day of the week becomes the weekend it falls in
    const midweek = renderWithAddress('/weekend?date=1991-01-16')
    expect((await addressWhen((_p, q) => q.get('date') !== '1991-01-16')).params.get('date')).toBe('1991-01-13')
    midweek.unmount()
    const game = renderWithAddress('/game')
    expect((await addressWhen((_p, q) => q.has('date'))).params.get('date')).toBe('1995-06-04')
    game.unmount()
    // a film's game is its opening weekend for good, so its address stays as it is
    renderWithAddress('/game/test_bravo')
    await screen.findByRole('heading', { level: 1, name: /Box Office Game: Test Film Bravo/ }, TIMEOUT)
    await screen.findByRole('region', { name: 'Number 1' }, TIMEOUT)
    expect(screen.getByTestId('address')).toHaveTextContent(/^\/game\/test_bravo$/)
  })

  it('names the newest of the old lists in the address', async () => {
    renderWithAddress('/lists')
    const { params } = await addressWhen((_p, q) => q.has('date'))
    expect(Object.fromEntries(params)).toEqual({ paper: 'Test Weekly', date: '1980-01-02' })
  })
})

describe('Static pages', () => {
  it('shows the data notes and the 9-row construction table on About', () => {
    renderAt('/about')
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('About BoxOfficeBozo')
    expect(bodyRows(screen.getByRole('table', { name: 'Construction progress' }))).toHaveLength(9)
  })

  it('answers every data question M8 asks for, in lines that fit a phone', () => {
    renderAt('/about')
    const notes = document.querySelector('pre.notes')!.textContent!
    for (const q of [
      'Where do the numbers come from, and on what terms?',
      'What does "domestic" mean?',
      'Are these final figures or estimates?',
      'How do baselines work?',
      'Why do CPI dollars and tickets rank films',
      'What about re-releases?',
      "What's still missing or rough?",
      'I found a mistake, or want something removed.',
    ]) {
      expect(notes).toContain(`Q: ${q}`)
    }
    const widest = Math.max(...notes.split('\n').map((l) => l.length))
    expect(widest).toBeLessThanOrEqual(NOTES_WIDTH)
  })

  it('lists every source on About and links each one in the footer', () => {
    renderAt('/about')
    const notes = document.querySelector('pre.notes')!.textContent!.replace(/\s+/g, ' ')
    const credits = screen.getByTestId('footer-credits')
    expect(within(credits).getAllByRole('link')).toHaveLength(SOURCES.length)
    expect(credits).toHaveTextContent('Not affiliated with IMDb, Box Office Mojo, The Numbers, or the Blank Check podcast.')
    for (const s of SOURCES) {
      expect(notes).toContain(`* ${s.label}: ${s.gives} Terms: ${s.terms}.`)
      expect(within(credits).getByRole('link', { name: s.label })).toHaveAttribute('href', s.url)
    }
  })

  it('credits TMDB with its logo and notice on About', () => {
    renderAt('/about')
    const logo = screen.getByRole('img', { name: 'TMDB' })
    expect(logo.closest('a')).toHaveAttribute('href', 'https://www.themoviedb.org/')
    expect(logo.closest('p')).toHaveTextContent(
      'This website uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.',
    )
  })

  it('renders the 404 page for unknown routes', () => {
    renderAt('/no/such/page')
    expect(screen.getByRole('heading', { level: 1, name: /404/ })).toBeInTheDocument()
  })
})
