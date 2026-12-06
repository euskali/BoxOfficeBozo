import { describe, expect, it } from 'vitest'
import { toReigns } from './champions'

describe('toReigns', () => {
  it("gives each #1 its total the day it took over, then its own totals until the next took over", () => {
    const champions = [
      { took_over: '1990-01-07', until: '1991-01-13', title_id: 'a', title: 'A', value: 300 },
      { took_over: '1991-01-13', until: null, title_id: 'b', title: 'B', value: 400 },
    ]
    const totals = [
      { title_id: 'a', as_of: '1989-12-31', value: 280 },
      { title_id: 'a', as_of: '1990-01-14', value: 320 },
      { title_id: 'a', as_of: '1991-01-13', value: 390 },
      { title_id: 'b', as_of: '1991-01-20', value: 450 },
      { title_id: 'b', as_of: '1991-01-27', value: null },
      { title_id: 'b', as_of: '1991-01-06', value: 350 },
    ]
    expect(toReigns(champions, totals, 2)).toEqual([
      {
        id: 'a',
        title: 'A',
        from: '1990-01-07',
        until: '1991-01-13',
        points: [
          { day: '1990-01-07', value: 600 },
          { day: '1990-01-14', value: 640 },
        ],
      },
      { id: 'b', title: 'B', from: '1991-01-13', until: null, points: [{ day: '1991-01-13', value: 800 }, { day: '1991-01-20', value: 900 }] },
    ])
  })

  it('leaves out a #1 with no total', () => {
    expect(toReigns([{ took_over: '1990-01-07', until: null, title_id: 'a', title: 'A', value: null }], [])).toEqual([])
  })
})
