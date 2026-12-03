// @vitest-environment node
import { expect, it } from 'vitest'
import * as main from './index'

it('exports only the handler, as the Workers runtime requires of the main module', () => {
  expect(Object.keys(main)).toEqual(['default'])
  expect(typeof main.default.fetch).toBe('function')
})
