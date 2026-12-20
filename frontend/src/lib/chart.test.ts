import { describe, expect, it } from 'vitest'

import { bars, linePoints, sentimentLinePath } from './chart'

describe('chart math', () => {
  it('returns an empty path when there is no data', () => {
    expect(sentimentLinePath([null, null], 100, 50)).toBe('')
    expect(linePoints([], 100, 50)).toEqual([])
  })

  it('centres a single value', () => {
    const path = sentimentLinePath([0.5], 100, 60, 10)
    expect(path).toBe('M50.0,20.0')
  })

  it('maps -1 to the bottom and +1 to the top padding', () => {
    const points = linePoints([-1, 0, 1], 100, 60, 10)
    expect(points).toHaveLength(3)
    expect(points[0]).toEqual({ x: 10, y: 50 })
    expect(points[1]).toEqual({ x: 50, y: 30 })
    expect(points[2]).toEqual({ x: 90, y: 10 })
  })

  it('skips null values while keeping the horizontal position', () => {
    const points = linePoints([-1, null, 1], 100, 60, 10)
    expect(points.map((point) => point.x)).toEqual([10, 90])
  })

  it('scales bars to the maximum value', () => {
    const out = bars([0, 5, 10], 100, 50, 4, 4)
    expect(out).toHaveLength(3)
    expect(out[0].height).toBe(0)
    expect(out[2].height).toBe(42)
    expect(out[1].height).toBeCloseTo(21)
    expect(out[2].x + out[2].width).toBeLessThanOrEqual(96)
  })

  it('handles an empty bar series', () => {
    expect(bars([], 100, 50)).toEqual([])
  })
})
