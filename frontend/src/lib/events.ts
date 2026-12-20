import type { CallDetail, CallEvent, Segment } from '../types'

export interface CallViewState {
  call: CallDetail
  events: CallEvent[]
  lastSeq: number
  fallbackReason: string | null
}

export function applySnapshot(call: CallDetail, lastSeq: number, previous?: CallViewState): CallViewState {
  return {
    call,
    events: previous ? previous.events : [],
    lastSeq: Math.max(lastSeq, previous ? previous.lastSeq : 0),
    fallbackReason: previous ? previous.fallbackReason : null,
  }
}

/**
 * Applies one event from the call WebSocket feed.
 *
 * Events at or below `state.lastSeq` are history: the snapshot already contains
 * their effect, so they only extend the event timeline. Events above `lastSeq`
 * are new state changes and are applied to the call. Duplicate seqs are ignored.
 */
export function applyEvent(state: CallViewState, event: CallEvent): CallViewState {
  if (state.events.some((item) => item.seq === event.seq)) return state
  const events = [...state.events, event].sort((a, b) => a.seq - b.seq).slice(-250)
  const fallbackReason =
    event.type === 'analysis.fallback'
      ? String(event.payload.reason ?? 'analyzer fallback')
      : state.fallbackReason
  if (event.seq <= state.lastSeq) {
    return { ...state, events, fallbackReason }
  }
  return {
    call: applyToCall(state.call, event),
    events,
    lastSeq: event.seq,
    fallbackReason,
  }
}

export function applyToCall(call: CallDetail, event: CallEvent): CallDetail {
  const payload = event.payload
  switch (event.type) {
    case 'call.started':
      return {
        ...call,
        status: typeof payload.phase === 'string' ? payload.phase : call.status,
        started_at: call.started_at ?? event.ts,
        error: null,
      }
    case 'transcript.ready':
      return {
        ...call,
        status: call.status === 'queued' || call.status === 'transcribing' ? 'analyzing' : call.status,
        segments_count: typeof payload.segments === 'number' ? payload.segments : call.segments_count,
        duration_ms: typeof payload.duration_ms === 'number' ? payload.duration_ms : call.duration_ms,
        transcript_source: typeof payload.source === 'string' ? payload.source : call.transcript_source,
      }
    case 'segment.analyzed':
      return { ...call, segments: upsertSegment(call.segments, segmentFromEvent(event)) }
    case 'call.analyzed':
      return {
        ...call,
        summary: typeof payload.summary === 'string' ? payload.summary : call.summary,
        overall_sentiment:
          typeof payload.overall_sentiment === 'number' ? payload.overall_sentiment : call.overall_sentiment,
        topics: Array.isArray(payload.topics) ? payload.topics : call.topics,
        action_items: Array.isArray(payload.action_items) ? payload.action_items : call.action_items,
        flags: Array.isArray(payload.flags) ? payload.flags : call.flags,
        analyzer: typeof payload.analyzer === 'string' ? payload.analyzer : call.analyzer,
      }
    case 'call.completed':
      return {
        ...call,
        status: 'done',
        processing_ms: typeof payload.processing_ms === 'number' ? payload.processing_ms : call.processing_ms,
        overall_sentiment:
          typeof payload.overall_sentiment === 'number' ? payload.overall_sentiment : call.overall_sentiment,
        finished_at: call.finished_at ?? event.ts,
        error: null,
      }
    case 'call.failed':
      return {
        ...call,
        status: 'failed',
        error: typeof payload.error === 'string' ? payload.error : 'pipeline failed',
        finished_at: call.finished_at ?? event.ts,
      }
    default:
      return call
  }
}

export function segmentFromEvent(event: CallEvent): Segment {
  const payload = event.payload
  return {
    idx: typeof payload.idx === 'number' ? payload.idx : 0,
    speaker: typeof payload.speaker === 'string' ? payload.speaker : 'unknown',
    start_ms: typeof payload.start_ms === 'number' ? payload.start_ms : 0,
    end_ms: typeof payload.end_ms === 'number' ? payload.end_ms : 0,
    text: typeof payload.text === 'string' ? payload.text : '',
    sentiment: typeof payload.sentiment === 'number' ? payload.sentiment : null,
    sentiment_label: typeof payload.label === 'string' ? payload.label : null,
    topic: typeof payload.topic === 'string' ? payload.topic : null,
    flags: Array.isArray(payload.flags) ? payload.flags : [],
  }
}

export function upsertSegment(segments: Segment[], incoming: Segment): Segment[] {
  const index = segments.findIndex((segment) => segment.idx === incoming.idx)
  if (index < 0) {
    return [...segments, incoming].sort((a, b) => a.idx - b.idx)
  }
  const next = [...segments]
  next[index] = incoming
  return next
}
