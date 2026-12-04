import { describe, expect, it } from 'vitest'
import { BAR_CELLS, textBar } from './textBar'

describe('textBar', () => {
  it('fills in proportion and keeps its width', () => {
    expect(textBar(0)).toBe(`[${'.'.repeat(BAR_CELLS)}]   0%`)
    expect(textBar(50)).toBe(`[${'#'.repeat(12)}${'.'.repeat(12)}]  50%`)
    expect(textBar(100)).toBe(`[${'#'.repeat(BAR_CELLS)}] 100%`)
    for (const p of [0, 7, 42, 99, 100]) expect(textBar(p)).toHaveLength(BAR_CELLS + 7)
  })

  it('clamps and rounds down odd values', () => {
    expect(textBar(-5)).toBe(textBar(0))
    expect(textBar(250)).toBe(textBar(100))
    expect(textBar(58.9)).toContain(' 58%')
  })
})
