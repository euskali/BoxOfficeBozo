import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import { runFixture } from '../test/fixtureDb'
import { filmDays } from '../queries'
import DayRun from './DayRun'

// film_days.sql on src/queries/testdata/daily_fixture.sql (test/fixtureDb.ts), rendered.
async function renderRun(titleId: string, highlight: string | null) {
  const rows = await runFixture(filmDays({ titleId }))
  render(
    <MemoryRouter>
      <DayRun rows={rows} highlight={highlight} />
    </MemoryRouter>,
  )
  return screen.getByRole('table', { name: /Every day the film has a daily gross for/ })
}

const cells = (row: HTMLElement) => [...row.querySelectorAll('th, td')].map((c) => c.textContent)

describe("a film's day-by-day run", () => {
  it('gives each day its weekday, day number, gross, changes, theaters and total, under its release', async () => {
    const table = await renderRun('day_charlie', '2003-05-04')
    // a row naming each release heads its days, in place of a Release column
    expect(within(table).queryByRole('columnheader', { name: 'Release' })).toBeNull()
    const rows = [...table.querySelectorAll('tbody tr')] as HTMLElement[]
    expect(rows.map(cells)).toEqual([
      ['Original release'],
      ['May 2 2003', 'Fri', '1', '$5,000,000', '–', '–', '1,000', '$5,000,000'],
      ['May 4 2003', 'Sun', '3', '$1,000,000', '–', '–', '1,000', '$7,000,000'],
      ['2010 Re-release'],
      ['Aug 27 2010', 'Fri', '1', '$500,000', '–', '–', '300', '$500,000'],
      ['Aug 28 2010', 'Sat', '2', '$600,000', '+20.0%', '–', '300', '$1,100,000'],
    ])
    expect(rows.map((r) => r.className)).toEqual(['group-row', '', 'hl', 'group-row', '', ''])
    expect(table.querySelectorAll('tbody')).toHaveLength(2)
    expect(within(rows[3]!).getByRole('rowheader', { name: '2010 Re-release' })).toHaveAttribute('colspan', '8')
    expect(within(rows[1]!).getByRole('link', { name: 'May 2 2003' })).toHaveAttribute('href', '/day?date=2003-05-02')
    expect(screen.getByRole('link', { name: 'capture 2' })).toHaveAttribute('href', 'https://web.archive.org/web/2/example.invalid/charlie2')
    expect(screen.getByText(/the Daily tab of its page on the old Box Office Mojo site and its release page/)).toBeInTheDocument()
  })

  it('names no release when there is one, and marks estimates and holidays', async () => {
    const table = await renderRun('day_alpha', null)
    expect(table.querySelector('tr.group-row')).toBeNull()
    const sunday = within(table.querySelector('tbody')!).getAllByRole('row')[2]!
    expect(cells(sunday).slice(0, 4)).toEqual(['May 4 2003', 'Sun (Test Day Off)', '3', '$15,000,000e (estimate)'])
    expect(screen.getByText(/still marked the day’s figure as an estimate/)).toBeInTheDocument()
  })
})
