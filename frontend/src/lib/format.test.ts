import { describe, expect, it } from 'vitest'

import {
  formatDuration,
  formatMs,
  formatPct,
  formatScore,
  sentimentClass,
  sentimentLabel,
  shortId,
  titleCase,
} from './format'

describe('format helpers', () => {
  it('formats sentiment scores with a sign', () => {
    expect(formatScore(0.25)).toBe('+0.25')
    expect(formatScore(-0.5)).toBe('-0.50')
    expect(formatScore(0)).toBe('0.00')
    expect(formatScore(null)).toBe('—')
  })

  it('formats percentages and null values', () => {
    expect(formatPct(0.3333)).toBe('33%')
    expect(formatPct(0.3333, 1)).toBe('33.3%')
    expect(formatPct(undefined)).toBe('—')
  })

  it('formats milliseconds and durations', () => {
    expect(formatMs(42)).toBe('42 ms')
    expect(formatMs(1540)).toBe('1.54 s')
    expect(formatMs(null)).toBe('—')
    expect(formatDuration(65000)).toBe('1:05')
    expect(formatDuration(9000)).toBe('0:09')
  })

  it('classifies sentiment labels at the same thresholds as the backend', () => {
    expect(sentimentLabel(0.2)).toBe('positive')
    expect(sentimentLabel(0.1)).toBe('neutral')
    expect(sentimentLabel(-0.2)).toBe('negative')
    expect(sentimentLabel(null)).toBe('unknown')
    expect(sentimentClass(-0.6)).toBe('sentiment-negative')
  })

  it('humanises snake_case and shortens ids', () => {
    expect(titleCase('callback_requested')).toBe('Callback Requested')
    expect(titleCase('done')).toBe('Done')
    expect(shortId('12345678-aaaa-bbbb')).toBe('12345678')
  })
})
