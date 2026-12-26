import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Row } from '../db/rows'
import { OverseasMarkets } from './Overseas'

const row = (o: Row): Row => ({
  release_id: 'r1', label: null, country_code: null, country: 'Spain', distributor: null, release_date: null,
  opening: null, total: 40e6, as_of: '2025-01-03', is_final: false, page: 'title_page',
  capture_url: 'https://web.archive.org/web/3/example.invalid/charlie', ...o,
})
const heads = () => screen.getAllByRole('columnheader').map((h) => h.textContent)

describe('OverseasMarkets', () => {
  it("leaves out the distributor for a title page's lifetime totals", () => {
    render(<OverseasMarkets rows={[row({ country_code: '00', total: 70e6 }), row({ release_date: '2023-07-20', opening: 10e6 })]} />)
    expect(heads()).toEqual(['Market', 'Opened', 'Opening', 'Total', 'As of'])
    expect(screen.getByRole('row', { name: /Spain/ }).textContent).toBe('SpainJul 20 2023$10,000,000$40,000,000Jan 3 2025')
    expect(screen.getByText(/every release together/)).toBeTruthy()
  })
  it('leaves out the openings too when the page has none', () => {
    render(<OverseasMarkets rows={[row({ country_code: '00', total: 70e6 }), row({})]} />)
    expect(heads()).toEqual(['Market', 'Total', 'As of'])
  })
  it('keeps every column for a Foreign tab', () => {
    render(<OverseasMarkets rows={[row({ page: 'foreign_tab', country_code: 'ES', distributor: 'Fox' })]} />)
    expect(heads()).toEqual(['Market', 'Distributor', 'Opened', 'Opening', 'Total', 'As of'])
    expect(screen.getByText(/Foreign tab/)).toBeTruthy()
  })
})
