import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import ListRanks from './ListRanks'

const list = (date: string, rank: number | null) => ({ publication: 'Variety', list_date: date, list_title: 'All-Time', rank, is_rental: true })

describe('ListRanks', () => {
  it('gives each list its year, linked, and the film’s rank on it', () => {
    const { container, getByRole } = render(
      <MemoryRouter>
        <ListRanks lists={[list('1949-01-05', 1), list('1950-01-18', 1), list('1961-01-04', 2), list('1980-01-09', 10)]} />
      </MemoryRouter>,
    )
    expect(container.textContent).toBe('Variety (rentals, not gross): 1949 #1, 1950 #1, 1961 #2, 1980 #10')
    expect(getByRole('link', { name: 'Variety, Jan 18 1950' })).toHaveAttribute('href', '/lists?paper=Variety&date=1950-01-18')
    // a long run of years wraps between lists, not inside one
    const unbroken = [...container.querySelectorAll('.whitespace-nowrap')].map((s) => s.textContent)
    expect(unbroken).toEqual(['1949 #1', '1950 #1', '1961 #2', '1980 #10'])
  })

  it('gives a dash where the film is typed in from below the top', () => {
    const { container } = render(
      <MemoryRouter>
        <ListRanks lists={[list('1949-01-05', 10), list('1956-01-04', null)]} />
      </MemoryRouter>,
    )
    expect(container.textContent).toBe(
      'Variety (rentals, not gross): 1949 #10, 1956 –further down (– further down than the top we typed in)',
    )
  })
})
