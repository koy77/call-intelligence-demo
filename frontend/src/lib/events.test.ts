import { describe, expect, it } from 'vitest'

import { applyEvent, applySnapshot, applyToCall, segmentFromEvent, upsertSegment } from './events'
import type { CallDetail, CallEvent, Segment } from '../types'

function makeCall(overrides: Partial<CallDetail> = {}): CallDetail {
  return {
    id: 'call-1',
    external_id: 'ext-1',
    channel: 'voice',
    agent: 'Olena K.',
    customer: 'Andriy M.',
    language: 'en',
    status: 'queued',
    error: null,
    source: 'provided',
    transcript_source: null,
    analyzer: null,
    summary: null,
    overall_sentiment: null,
    talk_ratio_agent: null,
    topics: [],
    action_items: [],
    flags: [],
    segments_count: null,
    duration_ms: null,
    processing_ms: null,
    last_seq: 1,
    created_at: '2026-12-19T10:00:00+00:00',
    started_at: null,
    finished_at: null,
    segments: [],
    ...overrides,
  }
}

function makeEvent(seq: number, type: string, payload: Record<string, unknown> = {}): CallEvent {
  return { seq, type, payload, ts: '2026-12-19T10:00:01+00:00' }
}

function makeSegment(overrides: Partial<Segment> = {}): Segment {
  return {
    idx: 0,
    speaker: 'agent',
    start_ms: 0,
    end_ms: 1000,
    text: 'hello',
    sentiment: 0.1,
    sentiment_label: 'neutral',
    topic: 'general',
    flags: [],
    ...overrides,
  }
}

describe('call event reducer', () => {
  it('applies live events in order and advances lastSeq', () => {
    let state = applySnapshot(makeCall(), 1)
    state = applyEvent(state, makeEvent(2, 'call.started', { phase: 'analyzing' }))
    expect(state.call.status).toBe('analyzing')
    expect(state.lastSeq).toBe(2)

    state = applyEvent(
      state,
      makeEvent(3, 'transcript.ready', { segments: 2, duration_ms: 4200, source: 'provided' }),
    )
    expect(state.call.segments_count).toBe(2)
    expect(state.call.duration_ms).toBe(4200)
    expect(state.call.transcript_source).toBe('provided')

    state = applyEvent(
      state,
      makeEvent(4, 'segment.analyzed', {
        idx: 1,
        speaker: 'customer',
        text: 'charged twice',
        start_ms: 1000,
        end_ms: 2600,
        sentiment: -0.5,
        label: 'negative',
        topic: 'billing',
        flags: ['churn_risk'],
      }),
    )
    expect(state.call.segments).toHaveLength(1)
    expect(state.call.segments[0]).toMatchObject({
      idx: 1,
      speaker: 'customer',
      text: 'charged twice',
      sentiment: -0.5,
      sentiment_label: 'negative',
      topic: 'billing',
      flags: ['churn_risk'],
    })

    state = applyEvent(
      state,
      makeEvent(5, 'call.analyzed', {
        summary: 'Customer was double charged.',
        overall_sentiment: -0.25,
        topics: ['billing', 'refund'],
        action_items: ['Refund the duplicate charge'],
        flags: ['churn_risk'],
        analyzer: 'heuristic',
      }),
    )
    expect(state.call.summary).toBe('Customer was double charged.')
    expect(state.call.topics).toEqual(['billing', 'refund'])
    expect(state.call.flags).toEqual(['churn_risk'])

    state = applyEvent(state, makeEvent(6, 'call.completed', { processing_ms: 41, overall_sentiment: -0.25 }))
    expect(state.call.status).toBe('done')
    expect(state.call.processing_ms).toBe(41)
    expect(state.events.map((event) => event.seq)).toEqual([2, 3, 4, 5, 6])
  })

  it('treats events at or below the snapshot seq as history only', () => {
    const state = applySnapshot(makeCall({ status: 'done', summary: 'final' }), 10)
    const next = applyEvent(state, makeEvent(7, 'call.completed', { processing_ms: 99 }))
    expect(next.call.status).toBe('done')
    expect(next.call.summary).toBe('final')
    expect(next.call.processing_ms).toBe(null)
    expect(next.lastSeq).toBe(10)
    expect(next.events.map((event) => event.seq)).toEqual([7])
  })

  it('ignores duplicate events', () => {
    let state = applySnapshot(makeCall(), 1)
    const event = makeEvent(2, 'call.started', { phase: 'analyzing' })
    state = applyEvent(state, event)
    const again = applyEvent(state, event)
    expect(again).toBe(state)
    expect(again.events).toHaveLength(1)
  })

  it('keeps history and the highest seq when a reconnect snapshot arrives', () => {
    let state = applySnapshot(makeCall(), 3)
    state = applyEvent(state, makeEvent(4, 'call.started', { phase: 'analyzing' }))
    const reconnected = applySnapshot(
      makeCall({ status: 'done', summary: 'from snapshot' }),
      9,
      state,
    )
    expect(reconnected.call.status).toBe('done')
    expect(reconnected.lastSeq).toBe(9)
    expect(reconnected.events.map((event) => event.seq)).toEqual([4])
  })

  it('records the fallback reason from analysis.fallback', () => {
    let state = applySnapshot(makeCall(), 1)
    state = applyEvent(
      state,
      makeEvent(2, 'analysis.fallback', { from: 'llm', to: 'heuristic', reason: 'llm_unreachable' }),
    )
    expect(state.fallbackReason).toBe('llm_unreachable')
  })

  it('marks failed calls with the pipeline error', () => {
    const call = applyToCall(
      makeCall(),
      makeEvent(3, 'call.failed', { error: 'PipelineFailed: asr_unavailable' }),
    )
    expect(call.status).toBe('failed')
    expect(call.error).toContain('asr_unavailable')
  })

  it('parses segment payloads with safe defaults', () => {
    const segment = segmentFromEvent(makeEvent(5, 'segment.analyzed', { idx: 2, text: 'hi' }))
    expect(segment).toMatchObject({
      idx: 2,
      speaker: 'unknown',
      start_ms: 0,
      end_ms: 0,
      text: 'hi',
      sentiment: null,
      flags: [],
    })
  })

  it('replaces a segment with the same idx and keeps ordering', () => {
    const segments = [makeSegment({ idx: 0 }), makeSegment({ idx: 2, text: 'second' })]
    const replaced = upsertSegment(segments, makeSegment({ idx: 0, text: 'updated' }))
    expect(replaced.map((s) => s.text)).toEqual(['updated', 'second'])
    const inserted = upsertSegment(replaced, makeSegment({ idx: 1, text: 'middle' }))
    expect(inserted.map((s) => s.idx)).toEqual([0, 1, 2])
  })
})
