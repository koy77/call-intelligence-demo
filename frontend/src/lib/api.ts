import type { CallDetail, CallList, IngestResponse, Overview, TimeseriesPoint } from '../types'

class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function parse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = response.statusText
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
      else if (body.detail) detail = JSON.stringify(body.detail)
    } catch {
      /* not json */
    }
    throw new ApiError(response.status, detail || `HTTP ${response.status}`)
  }
  return (await response.json()) as T
}

export async function fetchOverview(): Promise<Overview> {
  return parse<Overview>(await fetch('/api/analytics/overview'))
}

export async function fetchTimeseries(days = 14): Promise<TimeseriesPoint[]> {
  const body = await parse<{ days: number; points: TimeseriesPoint[] }>(
    await fetch(`/api/analytics/timeseries?days=${days}`),
  )
  return body.points
}

export interface CallQuery {
  q?: string
  status?: string
  limit?: number
  offset?: number
}

export async function fetchCalls(query: CallQuery = {}): Promise<CallList> {
  const params = new URLSearchParams()
  if (query.q) params.set('q', query.q)
  if (query.status) params.set('status', query.status)
  if (query.limit !== undefined) params.set('limit', String(query.limit))
  if (query.offset !== undefined) params.set('offset', String(query.offset))
  const suffix = params.toString() ? `?${params.toString()}` : ''
  return parse<CallList>(await fetch(`/api/calls${suffix}`))
}

export async function fetchCall(id: string): Promise<CallDetail> {
  return parse<CallDetail>(await fetch(`/api/calls/${encodeURIComponent(id)}`))
}

export interface CreateCallPayload {
  external_id?: string
  channel?: string
  agent?: string
  customer?: string
  transcript: string
}

export async function createCall(payload: CreateCallPayload): Promise<IngestResponse> {
  return parse<IngestResponse>(
    await fetch('/api/calls', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  )
}

export async function uploadCall(file: File, fields: Record<string, string> = {}): Promise<IngestResponse> {
  const form = new FormData()
  form.append('file', file)
  for (const [key, value] of Object.entries(fields)) {
    if (value) form.append(key, value)
  }
  return parse<IngestResponse>(await fetch('/api/calls/upload', { method: 'POST', body: form }))
}
