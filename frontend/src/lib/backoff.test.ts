import { describe, expect, it } from 'vitest'

import { backoffDelay } from './backoff'

describe('reconnect backoff', () => {
  it('grows exponentially and stays under the cap', () => {
    const delays = [0, 1, 2, 3, 4, 5].map((attempt) => backoffDelay(attempt, 500, 8000, () => 0.5))
    expect(delays[0]).toBe(500)
    expect(delays[1]).toBe(1000)
    expect(delays[2]).toBe(2000)
    expect(delays[3]).toBe(4000)
    expect(delays[5]).toBe(8000)
    expect(Math.max(...delays)).toBeLessThanOrEqual(8000)
  })

  it('keeps jitter bounded to ±10% of the step', () => {
    const low = backoffDelay(2, 500, 8000, () => 0)
    const high = backoffDelay(2, 500, 8000, () => 1)
    expect(low).toBe(1800)
    expect(high).toBe(2200)
  })
})
