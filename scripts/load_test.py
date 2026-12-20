#!/usr/bin/env python3
"""Concurrent ingest benchmark against a running stack.

POSTs N synthetic calls with a fixed concurrency, waits until all of them are
processed, then walks every call's event log and asserts it is gap-free.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = sorted((ROOT / "data" / "sample_calls").glob("sample-*.json"))


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return ordered[index]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default=os.environ.get("CALLINTEL_API", "http://127.0.0.1:18110"))
    parser.add_argument("--calls", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args()

    assert SAMPLES, "run scripts/gen_samples.py first"
    samples = [json.loads(path.read_text()) for path in SAMPLES]
    run_id = uuid.uuid4().hex[:8]
    payloads = []
    for i in range(args.calls):
        sample = dict(samples[i % len(samples)])
        sample["external_id"] = f"load-{run_id}-{i}"
        payloads.append(sample)

    client = httpx.Client(base_url=args.api, timeout=30.0)
    overview_before = client.get("/api/analytics/overview").json()
    done_before = overview_before["calls_done"]
    failed_before = overview_before["by_status"].get("failed", 0)

    def post(payload: dict) -> tuple[int, float, str | None]:
        started = time.perf_counter()
        response = httpx.post(f"{args.api}/api/calls", json=payload, timeout=30.0)
        elapsed_ms = (time.perf_counter() - started) * 1000
        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        return response.status_code, elapsed_ms, body.get("id")

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(post, payloads))
    ingest_seconds = time.perf_counter() - started

    statuses = [status for status, _, _ in results]
    ids = [call_id for _, _, call_id in results if call_id]
    assert all(status == 202 for status in statuses), f"unexpected ingest statuses: {set(statuses)}"
    assert len(ids) == args.calls, "every ingest must return an id"
    latencies = [latency for _, latency, _ in results]

    deadline = time.time() + args.timeout
    done_total = failed_total = 0
    while time.time() < deadline:
        overview = client.get("/api/analytics/overview").json()
        done_total = overview["calls_done"] - done_before
        failed_total = overview["by_status"].get("failed", 0) - failed_before
        if done_total + failed_total >= args.calls:
            break
        time.sleep(0.25)
    processing_seconds = time.perf_counter() - started
    overview_after = client.get("/api/analytics/overview").json()

    event_problems: list[str] = []
    checked_events = 0

    def check_events(call_id: str) -> tuple[bool, int, str | None]:
        response = httpx.get(f"{args.api}/api/calls/{call_id}/events", timeout=15.0)
        if response.status_code != 200:
            return False, 0, f"{call_id}: HTTP {response.status_code}"
        events = response.json()["events"]
        seqs = [event["seq"] for event in events]
        if seqs != list(range(1, len(seqs) + 1)):
            return False, len(events), f"{call_id}: non-contiguous seq"
        if not events or events[-1]["type"] != "call.completed":
            return False, len(events), f"{call_id}: missing call.completed"
        return True, len(events), None

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        for ok, count, problem in pool.map(check_events, ids):
            checked_events += count
            if not ok and problem:
                event_problems.append(problem)

    summary = {
        "calls": args.calls,
        "concurrency": args.concurrency,
        "ingest_seconds": round(ingest_seconds, 3),
        "ingest_p50_ms": round(statistics.median(latencies), 1),
        "ingest_p95_ms": round(percentile(latencies, 0.95), 1),
        "ingest_max_ms": round(max(latencies), 1),
        "pipeline_seconds": round(processing_seconds, 3),
        "throughput_calls_per_sec": round(args.calls / processing_seconds, 1),
        "done_delta": done_total,
        "failed_delta": failed_total,
        "avg_processing_ms": overview_after["avg_processing_ms"],
        "events_checked": checked_events,
        "event_problems": event_problems[:5],
    }
    print(json.dumps(summary, indent=2))
    return 0 if done_total == args.calls and not event_problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
