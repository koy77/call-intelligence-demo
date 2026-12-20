# CallIntel — conversation intelligence demo

[![ci](https://github.com/koy77/call-intelligence-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/koy77/call-intelligence-demo/actions/workflows/ci.yml)

A small, runnable slice of an AI speech-analytics platform: ingest a customer
conversation, transcribe/analyze it in the background, stream progress and
per-turn sentiment over WebSockets into a live Vue dashboard, and aggregate the
results across calls.

Built as a work sample for a **Senior Full-Stack Developer (AI Speech Analytics)**
role — not a mockup: real queue, real transactions, real pub/sub fan-out,
real-time UI, tests and a Docker Compose E2E.

![CallIntel dashboard](docs/dashboard.png)

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · Alembic · Celery · Redis ·
PostgreSQL 16 (stored `tsvector` + GIN) · WebSockets · Vue 3 + TypeScript + Vite ·
nginx · Docker Compose · GitHub Actions.

## What it does

- **Ingest** — `POST /api/calls` accepts turns, a `Agent:` / `Customer:` transcript,
  an uploaded `.txt`, or an audio file. Idempotent by caller `external_id` or
  content SHA-256; same key + different content is a `409`.
- **Async pipeline** — a Celery task moves the call through
  `queued → [transcribing] → analyzing → done | failed`, writes segments,
  topics, action items, flags and scores, and records every transition.
- **Live streaming** — each call has its own gap-free event log (`seq 1..N`).
  `GET /api/calls/{id}/events` replays it; `/ws/calls/{id}?after_seq=K` sends a
  snapshot plus missed events and then live events via Redis pub/sub.
- **Analytics** — KPI overview, 14-day volume/sentiment series, top topics,
  plus full-text transcript search (PostgreSQL FTS).
- **Dashboard** — KPI cards, filterable/searchable call table, ingest form with
  sample transcripts, call detail with summary, flags, per-turn sentiment chart,
  transcript, action items, talk ratio and event log. Everything live-updates
  over WebSockets; the socket auto-reconnects with exponential backoff.
- **Analysis engine** — LLM analyzer over any OpenAI-compatible Chat Completions
  endpoint with a strict JSON contract, one repair retry, and a deterministic
  heuristic fallback so calls never fail because a provider is down.
- **Failure paths** — audio uploaded without an ASR backend fails cleanly with
  `asr_unavailable`; a crashing analyzer marks the call `failed` with the error;
  a broker outage answers `503 queue_unavailable`; duplicate deliveries of the
  same task re-run idempotently.

## Architecture

```
                       POST /api/calls (idempotent)               ┌────────────────────┐
  Vue 3 + TS SPA ──▶ nginx ─────────────────────────────────────▶│ FastAPI API        │
  (Vite build)        :80     ─── GET /api/... (JSON) ───────────│ 2 uvicorn workers  │
       │                                                        └─────────┬──────────┘
       │ WS /ws/calls/{id}, /ws/analytics                                  │ enqueue
       ▼                                                                  ▼
  ┌─────────────────┐  call:{id}:events / analytics:events   ┌──────────────────────────┐
  │ FastAPI WS      │◀────────────────────────────────────────│ Redis (broker + pub/sub) │
  └─────────────────┘                                         └────────────┬─────────────┘
                                                                           │ consume
                                                                           ▼
                                                              ┌──────────────────────────┐
                                                              │ Celery worker (2 slots)  │
                                                              │ transcribe → analyze →   │
                                                              │ persist + emit events    │
                                                              └────────────┬─────────────┘
                                                                           ▼
                                                    PostgreSQL 16: calls · segments(tsvector GIN)
                                                                   call_events(UNIQUE call_id,seq)
                                                                   call_topics
```

**Pipeline states:** `queued → [transcribing] → analyzing → done | failed`

**Event stream for one call** (actual E2E run, 6-turn conversation):

```
#1  call.queued        {channel, turns, source}
#2  call.started       {phase, source}
#3  transcript.ready   {source, segments, duration_ms}
#4..#9 segment.analyzed {idx, speaker, text, start_ms, end_ms, sentiment, label, topic, flags}
#10 call.analyzed      {summary, overall_sentiment, topics, action_items, flags, analyzer}
#11 call.completed     {overall_sentiment, topics, processing_ms, segments}
```

`call.failed {error}` terminates failed calls. `analysis.fallback {from, to, reason}`
is emitted when the LLM analyzer fails and the deterministic analyzer takes over.

## Guarantees, and how they are enforced

| Guarantee | Mechanism | Proof |
| --- | --- | --- |
| A retried ingest never creates a second call | `UNIQUE calls.external_id` + content SHA-256; losing the insert race re-reads the winner | `test_same_external_id_is_idempotent_and_conflicts_on_new_content`, `test_content_hash_dedupes_without_external_id`, E2E replay/409 checks |
| Reconnecting never loses or duplicates an event | events are written in the same transaction as the state change, per-call `seq` with `UNIQUE(call_id, seq)`; WS subscribes to Redis **before** reading the snapshot, replays `seq > after_seq`, then dedupes live events by `seq` | `test_ws_call_snapshot_and_replay`, `test_ws_call_forwards_live_pubsub_event`, E2E gap-free sequence check, load test 11,500 events verified contiguous |
| Live updates reach clients on any API process | every WS connection holds its own Redis pub/sub subscription; the API runs 2 uvicorn workers | E2E analytics WS through nginx receives `call.completed` for a call processed by the worker |
| An LLM outage does not fail calls | strict Pydantic schema on model JSON, one repair attempt, then `AnalysisFailed` → heuristic analyzer + `analysis.fallback` event | `tests/test_llm_analyzer.py` (valid, fenced, repaired, double-invalid, HTTP error, missing segments) |
| Failures are visible, never stuck | `failed` status + `error` + `call.failed` event; Celery retries only transient `OperationalError`/`RedisError` (3 attempts, exponential backoff); permanent errors are recorded and acked | `test_audio_upload_without_asr_fails_cleanly`, `test_analyzer_crash_marks_call_failed`, E2E failure-path checks |
| At-least-once task delivery is safe | `task_acks_late` + idempotent `process_call` (re-run replaces derived rows in one transaction) | design in `backend/app/services/pipeline.py`; `process_call` returns `skipped: already_done` |
| Transcript search needs no extra infrastructure | stored `tsvector` column with a GIN index, queried with `plainto_tsquery` | `test_transcript_text_ingest_and_full_text_search`, E2E search checks |
| Tests never wipe demo data | test-suite derives and uses `<db>_test` and truncates only that database | `tests/conftest.py::_test_database_url` |

## Quickstart

```bash
docker compose up --build          # or: make up
# dashboard: http://localhost:18111
# API:       http://localhost:18110/docs (Swagger), /healthz, /readyz
```

Run a demo call from the dashboard (pick a sample transcript → **Analyze call**),
or from the shell:

```bash
curl -s -X POST http://localhost:18110/api/calls \
  -H 'Content-Type: application/json' \
  -d '{
    "external_id": "demo-001",
    "channel": "voice",
    "agent": "Olena K.",
    "customer": "Andriy M.",
    "transcript": "Agent: Thank you for calling, how can I help?\nCustomer: I was charged twice and I am really frustrated. I want a refund.\nAgent: I will send a corrected invoice today and I will follow up with billing."
  }'
# -> 202 {"id":"...","status":"queued","replayed":false,...}
# repeat the same request -> 200 {"replayed":true,...}
```

```bash
curl -s http://localhost:18110/api/calls/<id> | jq '{status, summary, overall_sentiment, topics, flags, action_items}'
curl -s http://localhost:18110/api/calls/<id>/events | jq '.events[] | {seq, type}'
curl -s 'http://localhost:18110/api/calls?q=refund' | jq '.total'
curl -s http://localhost:18110/api/analytics/overview | jq
```

Frontend dev mode (API must be up on `:18110`):

```bash
cd frontend && npm install && npm run dev      # http://127.0.0.1:5173, /api and /ws proxied to :18110
```

> **Compose network note:** the compose file pins subnet `10.231.0.0/24` because
> Docker's default address pools can be exhausted on a busy host. Change it if
> it collides with your network.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/healthz` | liveness |
| `GET` | `/readyz` | readiness: Postgres + Redis checks (200 / 503) |
| `POST` | `/api/calls` | ingest JSON (`turns` or `transcript`), idempotent; 202 new, 200 replay, 409 conflict, 422 validation, 503 queue down |
| `POST` | `/api/calls/upload` | multipart: audio file or `.txt` transcript + optional `external_id`, `channel`, `agent`, `customer` |
| `GET` | `/api/calls` | list + `status`, `q` (FTS), `limit`, `offset` |
| `GET` | `/api/calls/{id}` | call with segments, topics, action items, flags, `last_seq` |
| `GET` | `/api/calls/{id}/events?after_seq=` | event log page (for replay / debugging) |
| `GET` | `/api/analytics/overview` | KPIs, status counts, top topics |
| `GET` | `/api/analytics/timeseries?days=14` | per-day calls, avg sentiment, negative share |
| `WS` | `/ws/calls/{id}?after_seq=` | snapshot + missed events + live events (deduped by `seq`, 15 s ping) |
| `WS` | `/ws/analytics` | KPI snapshot + every `call.completed` / `call.failed` |

WebSocket envelope:

```json
{"type": "snapshot", "call": {…}, "last_seq": 11}
{"type": "event", "event": {"call_id": "…", "seq": 4, "type": "segment.analyzed", "payload": {…}, "ts": "2026-12-20T09:00:00+00:00"}}
{"type": "ping", "ts": 1797000000.0}
```

## Analysis engines

Configured by environment (`ANALYZER=auto|heuristic|llm`):

- **`llm`** — any OpenAI-compatible `/chat/completions` endpoint:
  `LLM_BASE_URL`, `LLM_MODEL`, optional `LLM_API_KEY`, `LLM_TIMEOUT_S`.
  The model receives the numbered transcript and must return one JSON object
  (`summary`, `overall_sentiment`, `topics`, `action_items`, `flags`,
  per-turn `segments`). Invalid JSON or a schema violation gets exactly one
  repair request; a second failure raises and the pipeline falls back to the
  heuristic analyzer, emitting `analysis.fallback` with the reason.
- **`heuristic`** — deterministic offline analyzer: lexicon sentiment with
  negation window, stem-matched keyword topics, sentence-level action items,
  and rules for `churn_risk`, `escalation`, `callback_requested`, `unresolved`.
  Used as the default in `auto` mode when no LLM is configured and as the
  fallback otherwise.
- **What was actually run here:** the live stack in the measurements below ran
  with `ANALYZER=heuristic`. The LLM client is exercised by unit tests against
  a mocked HTTP transport (`httpx.MockTransport`), not by a paid provider call
  in CI. To use a real model, set the three `LLM_*` variables and restart.

**ASR:** the pipeline has a pluggable transcriber. `ASR_BACKEND=none` (default)
means audio uploads are accepted, queued, and then fail transparently with
`asr_unavailable`. Install `backend/requirements-asr.txt`, set
`ASR_BACKEND=whisper` (`WHISPER_MODEL=tiny` by default) to transcribe audio with
faster-whisper. Single-channel audio is stored as `speaker=unknown`; diarisation
is deliberately out of scope. The Whisper adapter is thin and is the only part
of the pipeline not covered by an automated test.

## Tests and CI

```bash
make venv                 # .venv with backend + dev requirements (needs uv)
make test-backend         # 39 tests: unit + integration against real Postgres and Redis
make test-frontend        # 21 tests (vitest) + vue-tsc --noEmit
make lint                 # ruff check
make e2e                  # disposable compose stack, 39 end-to-end checks
make load                 # 200 concurrent calls against a running stack
```

- **Backend (39 tests, ~2.5 s):** `test_heuristic.py` (sentiment, negation,
  topic stems, action items, flags, determinism), `test_llm_analyzer.py`
  (schema parsing, repair retry, fenced JSON, missing segments, HTTP errors),
  `test_transcript.py`, and `test_api.py` — full HTTP integration against real
  PostgreSQL 16 + Redis 7 using eager Celery: idempotency/conflict, content
  dedupe, ingest → done, event ordering, FTS search, analytics, validation,
  upload, ASR failure, analyzer crash, WebSocket snapshot/replay/live pub/sub,
  health/readiness.
- **Frontend (21 tests, vitest, node env):** pure call-event reducer (live
  apply, history events vs snapshot dedupe, reconnect merge, fallback, failure,
  segment upsert), formatting, SVG chart math, reconnect backoff. `vue-tsc
  --noEmit` type-checks the SFCs; `vite build` produces 98 KB JS (37 KB gzip) +
  12 KB CSS.
- **E2E (`scripts/e2e.py`, 39 checks):** runs against the real Compose stack
  through nginx: readiness, static app, POST → live WS stream with gap-free
  `seq`, replay, 409 conflict, FTS, analytics REST, validation 422, audio
  failure path, analytics WS pub/sub through the nginx WebSocket proxy.
  `scripts/e2e.sh` wipes compose volumes first.
- **CI (`.github/workflows/ci.yml`):** `backend` (ruff + pytest with Postgres and
  Redis service containers), `frontend` (npm ci, typecheck, vitest, build), and
  `e2e` (`docker compose up --build` + `python scripts/e2e.py`, logs on failure).

## Measured numbers

Environment: 12 logical CPUs, 31 GB RAM, Linux 5.15; two uvicorn workers, one
Celery worker with concurrency 2, Postgres 16 and Redis 7 in Docker on the same
machine. Analyzer: heuristic. All figures below are from actual runs of the
final code in this repository.

**End-to-end (fresh volumes, `scripts/e2e.sh`):** 39/39 checks passed;
`E2E OK checks=39 events=12 live_seconds=2.56 samples_available=24`.

**Concurrent ingest (`scripts/load_test.py`):**

| Run | Result |
| --- | --- |
| 300 calls, concurrency 16 | 300 done, 0 failed; ingest p50 **72 ms**, p95 **389 ms**, max 583 ms; all processed in **12.8 s** (23.5 calls/s end-to-end); avg processing 37 ms; **3,451 events** verified contiguous |
| 1,000 calls, concurrency 32 | 1,000 done, 0 failed; ingest p50 **155 ms**, p95 **272 ms**, max 413 ms; all processed in **13.9 s** (72 calls/s end-to-end); avg processing **18 ms**; **11,500 events** verified gap-free, 0 problems |

The workload is CPU-light (heuristic rules, 6–7 turns per call), so these
numbers mostly measure ingest, Postgres, Celery and Redis round-trips — an LLM
in the loop would dominate latency and is bounded by `LLM_TIMEOUT_S` plus one
repair attempt.

## Repository layout

```
backend/
  app/
    main.py              FastAPI app
    api/                 calls, analytics, health, ws routers
    services/            ingest (idempotency), pipeline (Celery phases), events (log+pubsub), analytics
    analysis/            heuristic analyzer, LLM analyzer, prompts, shared types
    asr/                 transcript parsing/timings + optional faster-whisper adapter
    models.py            SQLAlchemy models (events seq, tsvector GIN, topics)
    worker.py            Celery app + process_call task
  alembic/               initial migration
  tests/                 39 tests (unit + integration on <db>_test)
frontend/
  src/components/        KpiCards, CallsTable, CallDetail, IngestPanel, TrendChart, SentimentChart, TopicBars
  src/composables/       useLiveSocket (auto-reconnect + backoff)
  src/lib/               typed API client, event reducer, chart math, samples, formatting (+tests)
  nginx.conf             serves SPA, proxies /api and /ws (WebSocket upgrade)
scripts/
  gen_samples.py         24 deterministic sample conversations (data/sample_calls/)
  e2e.py, e2e.sh         39-check end-to-end against the compose stack
  load_test.py           concurrent ingest benchmark + event-log verification
docker-compose.yml       db, redis, api, worker, web
.github/workflows/ci.yml backend · frontend · e2e
```

About 2,250 lines of Python application code (+ 670 lines of tests) and 2,650
lines of Vue/TypeScript/CSS including tests.

## Deliberately out of scope

This is a focused work sample, not a finished product. Not included on purpose:
authentication/tenancy, recording retention and PII redaction, speaker
diarisation, Kubernetes/Traefik manifests (compose only), OpenSearch (PostgreSQL
FTS is sufficient at this size; the query sits in one function), prompt
management UI, Prometheus metrics, and LLM response caching. The natural next
steps in a real service would be an outbox relay for guaranteed publish (today
replay-from-DB covers missed publishes), a dead-letter queue for failed tasks,
and paginated LLM analysis for calls longer than `MAX_TRANSCRIPT_CHARS`.

## License

MIT — see [LICENSE](LICENSE).
