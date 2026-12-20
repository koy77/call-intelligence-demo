export type CallStatus = 'queued' | 'transcribing' | 'analyzing' | 'done' | 'failed'

export interface CallSummary {
  id: string
  external_id: string | null
  channel: string
  agent: string | null
  customer: string | null
  language: string
  status: CallStatus | string
  error: string | null
  source: string
  transcript_source: string | null
  analyzer: string | null
  summary: string | null
  overall_sentiment: number | null
  talk_ratio_agent: number | null
  topics: string[]
  action_items: string[]
  flags: string[]
  segments_count: number | null
  duration_ms: number | null
  processing_ms: number | null
  last_seq: number
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface Segment {
  idx: number
  speaker: string
  start_ms: number
  end_ms: number
  text: string
  sentiment: number | null
  sentiment_label: string | null
  topic: string | null
  flags: string[]
}

export interface CallDetail extends CallSummary {
  segments: Segment[]
}

export interface CallEvent {
  call_id?: string
  seq: number
  type: string
  payload: Record<string, any>
  ts: string
}

export interface TopicCount {
  topic: string
  calls: number
  mentions: number
}

export interface Overview {
  calls_total: number
  calls_done: number
  calls_today: number
  avg_sentiment: number | null
  negative_share: number | null
  avg_processing_ms: number | null
  avg_talk_ratio: number | null
  by_status: Record<string, number>
  top_topics: TopicCount[]
}

export interface TimeseriesPoint {
  date: string
  calls: number
  avg_sentiment: number | null
  negative_share: number | null
}

export interface CallList {
  items: CallSummary[]
  total: number
  limit: number
  offset: number
}

export interface IngestResponse {
  id: string
  status: string
  replayed: boolean
  detail_url: string
  events_url: string
}

export type CallWsMessage =
  | { type: 'snapshot'; call: CallDetail; last_seq: number }
  | { type: 'event'; event: CallEvent }
  | { type: 'ping'; ts: number }
  | { type: 'error'; error: string }

export type AnalyticsWsMessage =
  | { type: 'snapshot'; overview: Overview; timeseries: TimeseriesPoint[] }
  | { type: 'event'; event: CallEvent }
  | { type: 'ping'; ts: number }
