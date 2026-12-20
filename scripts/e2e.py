#!/usr/bin/env python3
"""End-to-end check against a running docker-compose stack.

Verifies: readiness, web proxy, ingest -> Celery -> WS live stream, idempotent
replay + conflict, full-text search, failure path for audio without ASR,
analytics endpoints and the analytics WebSocket through nginx.
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

API = os.environ.get("CALLINTEL_API", "http://127.0.0.1:18110")
WEB = os.environ.get("CALLINTEL_WEB", "http://127.0.0.1:18111")
WS_API = API.replace("http", "ws", 1)
WS_WEB = WEB.replace("http", "ws", 1)
ROOT = Path(__file__).resolve().parent.parent
SAMPLES = sorted((ROOT / "data" / "sample_calls").glob("sample-*.json"))


class Check:
    def __init__(self) -> None:
        self.passed = 0

    def ok(self, condition: bool, message: str) -> None:
        if not condition:
            raise AssertionError(f"FAILED: {message}")
        self.passed += 1
        print(f"  ok  {message}")


def wait_ready(client: httpx.Client, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    last: object = None
    while time.time() < deadline:
        try:
            response = client.get("/readyz")
            body = response.json()
            if response.status_code == 200 and body.get("checks") == {"db": True, "redis": True}:
                return body
            last = body
        except Exception as exc:  # pragma: no cover - startup race
            last = exc
        time.sleep(0.5)
    raise AssertionError(f"stack is not ready: {last}")


def wait_web(client: httpx.Client, timeout: float = 45.0) -> None:
    """nginx and its upstream need a moment after `compose up -d` returns."""
    deadline = time.time() + timeout
    last: object = None
    while time.time() < deadline:
        try:
            response = client.get("/api/analytics/overview")
            if response.status_code == 200:
                return
            last = response.status_code
        except httpx.HTTPError as exc:
            last = exc
        time.sleep(0.3)
    raise AssertionError(f"web proxy is not ready: {last}")


def wait_call(client: httpx.Client, call_id: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = client.get(f"/api/calls/{call_id}").json()
        if last.get("status") in ("done", "failed"):
            return last
        time.sleep(0.1)
    raise AssertionError(f"call {call_id} did not finish: {last}")


def collect_call_events(ws_url: str, timeout: float = 30.0) -> tuple[dict, list[dict]]:
    snapshot: dict | None = None
    events: list[dict] = []
    deadline = time.time() + timeout
    with connect(ws_url, open_timeout=5, max_size=4 * 1024 * 1024) as ws:
        while time.time() < deadline:
            try:
                raw = ws.recv(timeout=max(0.1, deadline - time.time()))
            except TimeoutError:
                break
            message = json.loads(raw)
            if message["type"] == "snapshot":
                snapshot = message
            elif message["type"] == "event":
                events.append(message["event"])
                if message["event"]["type"] == "call.completed":
                    break
            elif message["type"] == "error":
                raise AssertionError(f"websocket error: {message}")
    if snapshot is None:
        raise AssertionError("no snapshot received")
    return snapshot, events


def contiguous(seqs: list[int]) -> bool:
    return seqs == list(range(1, len(seqs) + 1))


def main() -> int:
    check = Check()
    run_id = uuid.uuid4().hex[:8]
    assert SAMPLES, "run scripts/gen_samples.py first"

    with httpx.Client(base_url=API, timeout=15.0) as client, httpx.Client(base_url=WEB, timeout=15.0) as web:
        ready = wait_ready(client)
        check.ok(ready["status"] == "ok", "/readyz reports db+redis ready")
        wait_web(web)

        check.ok(web.get("/api/analytics/overview").status_code == 200, "nginx proxies /api to the API")
        html = web.get("/").text
        check.ok('<div id="app">' in html, "nginx serves the built Vue app")
        check.ok(client.get("/healthz").json() == {"status": "ok"}, "/healthz is alive")

        # --- 1. ingest -> live WS ------------------------------------------------
        sample = json.loads(SAMPLES[0].read_text())
        payload = dict(sample, external_id=f"e2e-{run_id}-call-1")
        started = time.time()
        created = client.post("/api/calls", json=payload)
        check.ok(created.status_code == 202, "POST /api/calls returns 202")
        call_id = created.json()["id"]
        snapshot, events = collect_call_events(f"{WS_API}/ws/calls/{call_id}?after_seq=0")
        live_seconds = time.time() - started
        check.ok(snapshot["call"]["id"] == call_id, "WS snapshot describes the call")
        seqs = [event["seq"] for event in events]
        check.ok(contiguous(seqs), f"event seq is gap-free 1..{len(seqs)}")
        types = [event["type"] for event in events]
        check.ok(types[0] == "call.queued", "first event is call.queued")
        check.ok(types[-1] == "call.completed", "last event is call.completed")
        check.ok(types.count("segment.analyzed") == len(payload["turns"]), "one segment.analyzed per turn")
        check.ok(all(event.get("call_id") == call_id for event in events), "events carry call_id")

        detail = wait_call(client, call_id)
        check.ok(detail["status"] == "done", "call reached status=done")
        check.ok(detail["segments_count"] == len(payload["turns"]), "all turns are stored as segments")
        check.ok(detail["analyzer"] == "heuristic", "default analyzer is the deterministic one")
        check.ok(bool(detail["summary"]), "summary is populated")
        check.ok(np_sorted(detail["segments"]), "segments are ordered by idx")
        check.ok(detail["last_seq"] == len(seqs), "detail.last_seq matches event count")

        # --- 2. idempotency ------------------------------------------------------
        replay = client.post("/api/calls", json=payload)
        check.ok(replay.status_code == 200 and replay.json()["replayed"] is True, "same payload is replayed")
        check.ok(replay.json()["id"] == call_id, "replay returns the same call id")
        changed = dict(payload, turns=payload["turns"][:-1])
        conflict = client.post("/api/calls", json=changed)
        check.ok(conflict.status_code == 409, "same external_id with new content is a 409")
        check.ok(conflict.json()["detail"]["code"] == "idempotency_conflict", "conflict has a machine-readable code")

        # --- 3. search + analytics ----------------------------------------------
        found = client.get("/api/calls", params={"q": "refund"}).json()
        check.ok(any(item["id"] == call_id for item in found["items"]), "full-text search finds the call by transcript")
        check.ok(client.get("/api/calls", params={"q": f"zzz{run_id}"}).json()["total"] == 0, "search misses nonsense terms")

        overview = client.get("/api/analytics/overview").json()
        check.ok(overview["calls_done"] >= 1, "overview counts completed calls")
        check.ok(overview["avg_sentiment"] is not None, "overview exposes avg sentiment")
        check.ok(len(overview["top_topics"]) >= 1, "overview lists topics")
        check.ok(overview["avg_processing_ms"] is not None, "overview exposes processing time")
        series = client.get("/api/analytics/timeseries", params={"days": 7}).json()
        check.ok(len(series["points"]) == 7, "timeseries returns 7 daily points")
        check.ok(series["points"][-1]["calls"] >= 1, "today has at least one call")

        # --- 4. validation and failure path -------------------------------------
        check.ok(client.post("/api/calls", json={}).status_code == 422, "empty body is rejected with 422")
        audio = client.post(
            "/api/calls/upload",
            files={"file": ("noise.wav", b"RIFF----WAVEfmt-not-really-audio", "audio/wav")},
            data={"external_id": f"e2e-{run_id}-audio"},
        )
        check.ok(audio.status_code == 202, "audio upload is accepted for async processing")
        failed = wait_call(client, audio.json()["id"])
        check.ok(failed["status"] == "failed", "audio without ASR ends as failed")
        check.ok("asr_unavailable" in (failed["error"] or ""), "failure reason is asr_unavailable")
        failed_events = client.get(f"/api/calls/{failed['id']}/events").json()["events"]
        check.ok(failed_events[-1]["type"] == "call.failed", "failure emits call.failed")

        # --- 5. analytics WS through nginx + live fan-out -------------------------
        with connect(f"{WS_WEB}/ws/analytics", open_timeout=5, max_size=4 * 1024 * 1024) as ws:
            snapshot_message = json.loads(ws.recv(timeout=5))
            check.ok(snapshot_message["type"] == "snapshot", "analytics WS starts with a snapshot")
            check.ok(snapshot_message["overview"]["calls_done"] >= 1, "analytics snapshot has KPI data")

            second = json.loads(SAMPLES[1].read_text())
            second_payload = dict(second, external_id=f"e2e-{run_id}-call-2")
            second = client.post("/api/calls", json=second_payload)
            check.ok(second.status_code == 202, "second call is queued")
            second_id = second.json()["id"]
            received = None
            deadline = time.time() + 30
            while time.time() < deadline:
                try:
                    raw = ws.recv(timeout=max(0.1, deadline - time.time()))
                except TimeoutError:
                    break
                message = json.loads(raw)
                if (
                    message.get("type") == "event"
                    and message["event"]["type"] == "call.completed"
                    and message["event"].get("call_id") == second_id
                ):
                    received = message["event"]
                    break
            check.ok(received is not None, "analytics WS receives call.completed via Redis pub/sub")
            second_detail = wait_call(client, second_id)
            check.ok(second_detail["status"] == "done", "second call finished as done")

    total = len(SAMPLES)
    print(f"\nE2E OK  checks={check.passed}  events={len(seqs)}  live_seconds={live_seconds:.2f}  samples_available={total}")
    return 0


def np_sorted(segments: list[dict]) -> bool:
    return [segment["idx"] for segment in segments] == sorted(segment["idx"] for segment in segments)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AssertionError, WebSocketException, httpx.HTTPError) as exc:
        print(f"\nE2E FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
