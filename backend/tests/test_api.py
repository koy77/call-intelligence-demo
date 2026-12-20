from __future__ import annotations

import json
import time

import redis as redis_lib
from fastapi.testclient import TestClient

from app.config import settings
from app.schemas import CallCreate, TurnIn
from app.services.events import ANALYTICS_CHANNEL, call_channel
from tests.samples import BILLING_TRANSCRIPT, BILLING_TURNS

EXPECTED_TURN_COUNT = len(BILLING_TURNS)


def _payload(external_id: str | None = "call-001") -> dict:
    payload = {
        "channel": "voice",
        "agent": "Olena K.",
        "customer": "Andriy M.",
        "turns": BILLING_TURNS,
    }
    if external_id is not None:
        payload["external_id"] = external_id
    return payload


def test_schema_model_accepts_transcript_text():
    model = CallCreate.model_validate(
        {"external_id": "x", "transcript": BILLING_TRANSCRIPT, "customer": "Andriy"}
    )
    assert model.turns is None
    assert model.transcript and "refund" in model.transcript


def test_schema_model_accepts_turn_objects():
    model = CallCreate.model_validate(
        {"turns": [TurnIn(speaker="agent", text="hello").model_dump()]}
    )
    assert len(model.turns or []) == 1


def test_ingest_processes_call_and_records_ordered_events(client: TestClient):
    response = client.post("/api/calls", json=_payload())
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["replayed"] is False
    call_id = body["id"]

    detail = client.get(f"/api/calls/{call_id}").json()
    assert detail["status"] == "done"
    assert detail["segments_count"] == EXPECTED_TURN_COUNT
    assert detail["analyzer"] == "heuristic"
    assert detail["summary"]
    assert "billing" in detail["topics"]
    assert "churn_risk" in detail["flags"]
    assert detail["action_items"]
    assert detail["overall_sentiment"] is not None
    assert 0.0 <= detail["talk_ratio_agent"] <= 1.0
    assert len(detail["segments"]) == EXPECTED_TURN_COUNT
    assert detail["segments"][1]["speaker"] == "customer"
    assert detail["segments"][1]["sentiment_label"] == "negative"
    assert detail["segments"][1]["topic"] == "billing"

    events = client.get(f"/api/calls/{call_id}/events").json()
    seqs = [e["seq"] for e in events["events"]]
    assert seqs == list(range(1, len(seqs) + 1))
    types = [e["type"] for e in events["events"]]
    assert types[0] == "call.queued"
    assert types[1] == "call.started"
    assert types[2] == "transcript.ready"
    assert types.count("segment.analyzed") == EXPECTED_TURN_COUNT
    assert types[-2:] == ["call.analyzed", "call.completed"]


def test_same_external_id_is_idempotent_and_conflicts_on_new_content(client: TestClient):
    first = client.post("/api/calls", json=_payload("idem-1"))
    assert first.status_code == 202
    second = client.post("/api/calls", json=_payload("idem-1"))
    assert second.status_code == 200
    assert second.json()["replayed"] is True
    assert second.json()["id"] == first.json()["id"]

    changed = _payload("idem-1")
    changed["turns"] = [dict(t) for t in BILLING_TURNS]
    changed["turns"][0] = {"speaker": "agent", "text": "A completely different opening line."}
    conflict = client.post("/api/calls", json=changed)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "idempotency_conflict"

    listed = client.get("/api/calls").json()
    assert listed["total"] == 1


def test_content_hash_dedupes_without_external_id(client: TestClient):
    first = client.post("/api/calls", json=_payload(None))
    second = client.post("/api/calls", json=_payload(None))
    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json()["replayed"] is True
    assert client.get("/api/calls").json()["total"] == 1


def test_transcript_text_ingest_and_full_text_search(client: TestClient):
    response = client.post(
        "/api/calls",
        json={"external_id": "text-1", "transcript": BILLING_TRANSCRIPT, "customer": "Andriy"},
    )
    assert response.status_code == 202, response.text
    call_id = response.json()["id"]

    found = client.get("/api/calls", params={"q": "refund"}).json()
    assert found["total"] == 1
    assert found["items"][0]["id"] == call_id

    missing = client.get("/api/calls", params={"q": "helicopter"}).json()
    assert missing["total"] == 0


def test_validation_errors(client: TestClient):
    assert client.post("/api/calls", json={}).status_code == 422
    both = {"transcript": BILLING_TRANSCRIPT, "turns": BILLING_TURNS}
    assert client.post("/api/calls", json=both).status_code == 422
    empty = {"transcript": "   "}
    assert client.post("/api/calls", json=empty).status_code == 422
    unknown_field = {"turns": BILLING_TURNS[:1], "bogus": 1}
    assert client.post("/api/calls", json=unknown_field).status_code == 422
    bad_speaker = {"turns": [{"speaker": "robot", "text": "hi"}]}
    assert client.post("/api/calls", json=bad_speaker).status_code == 422


def test_upload_transcript_file(client: TestClient):
    files = {"file": ("call.txt", BILLING_TRANSCRIPT.encode("utf-8"), "text/plain")}
    response = client.post("/api/calls/upload", files=files, data={"external_id": "upload-1"})
    assert response.status_code == 202, response.text
    detail = client.get(f"/api/calls/{response.json()['id']}").json()
    assert detail["status"] == "done"
    assert detail["source"] == "provided"
    assert detail["transcript_source"] == "provided"


def test_upload_rejects_unknown_extension(client: TestClient):
    files = {"file": ("call.pdf", b"%PDF-1.4", "application/pdf")}
    response = client.post("/api/calls/upload", files=files)
    assert response.status_code == 415


def test_audio_upload_without_asr_fails_cleanly(client: TestClient):
    files = {"file": ("call.wav", b"RIFF----WAVEfmt-data", "audio/wav")}
    response = client.post("/api/calls/upload", files=files, data={"external_id": "audio-1"})
    assert response.status_code == 202, response.text
    call_id = response.json()["id"]
    detail = client.get(f"/api/calls/{call_id}").json()
    assert detail["status"] == "failed"
    assert "asr_unavailable" in detail["error"]
    events = client.get(f"/api/calls/{call_id}/events").json()["events"]
    assert events[-1]["type"] == "call.failed"


def test_analyzer_crash_marks_call_failed(client: TestClient, monkeypatch):
    class BoomAnalyzer:
        name = "boom"

        def analyze(self, turns, context):
            raise RuntimeError("analyzer exploded")

    monkeypatch.setattr("app.services.pipeline.get_analyzer", lambda: BoomAnalyzer())
    response = client.post("/api/calls", json=_payload("boom-1"))
    assert response.status_code == 202
    detail = client.get(f"/api/calls/{response.json()['id']}").json()
    assert detail["status"] == "failed"
    assert "analyzer exploded" in detail["error"]
    events = client.get(f"/api/calls/{detail['id']}/events").json()["events"]
    assert [e["type"] for e in events][-1] == "call.failed"


def test_analytics_overview_and_timeseries(client: TestClient):
    assert client.post("/api/calls", json=_payload("an-1")).status_code == 202
    assert client.post("/api/calls", json=_payload("an-2")).status_code == 202

    overview = client.get("/api/analytics/overview").json()
    assert overview["calls_total"] == 2
    assert overview["calls_done"] == 2
    assert overview["calls_today"] == 2
    assert overview["by_status"]["done"] == 2
    assert overview["avg_sentiment"] is not None
    assert overview["negative_share"] is not None
    assert overview["avg_processing_ms"] is not None
    assert overview["top_topics"][0]["topic"] == "billing"

    series = client.get("/api/analytics/timeseries", params={"days": 7}).json()
    assert series["days"] == 7
    assert len(series["points"]) == 7
    assert series["points"][-1]["calls"] == 2


def test_health_and_readiness(client: TestClient):
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"db": True, "redis": True}


def test_ws_call_snapshot_and_replay(client: TestClient):
    created = client.post("/api/calls", json=_payload("ws-1")).json()
    call_id = created["id"]
    total_events = len(client.get(f"/api/calls/{call_id}/events").json()["events"])

    with client.websocket_connect(f"/ws/calls/{call_id}?after_seq=4") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert snapshot["call"]["id"] == call_id
        assert snapshot["call"]["status"] == "done"
        assert len(snapshot["call"]["segments"]) == EXPECTED_TURN_COUNT
        assert snapshot["last_seq"] == total_events
        replayed = [ws.receive_json() for _ in range(total_events - 4)]
        seqs = [m["event"]["seq"] for m in replayed]
        assert seqs == list(range(5, total_events + 1))
        assert all(m["type"] == "event" for m in replayed)
        assert replayed[-1]["event"]["type"] == "call.completed"


def test_ws_call_forwards_live_pubsub_event(client: TestClient):
    created = client.post("/api/calls", json=_payload("ws-2")).json()
    call_id = created["id"]
    events = client.get(f"/api/calls/{call_id}/events").json()["events"]
    last_seq = events[-1]["seq"]

    with client.websocket_connect(f"/ws/calls/{call_id}?after_seq={last_seq}") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        time.sleep(0.5)  # let the server finish SUBSCRIBE
        client_redis = redis_lib.Redis.from_url(settings.redis_url)
        payload = {
            "seq": last_seq + 1,
            "type": "call.heartbeat",
            "payload": {"note": "live"},
            "ts": "2026-12-19T00:00:00+00:00",
        }
        client_redis.publish(call_channel(call_id), json.dumps(payload))
        client_redis.close()
        message = ws.receive_json()
        assert message["type"] == "event"
        assert message["event"]["seq"] == last_seq + 1
        assert message["event"]["type"] == "call.heartbeat"


def test_ws_analytics_snapshot_and_live_event(client: TestClient):
    assert client.post("/api/calls", json=_payload("ws-3")).status_code == 202
    with client.websocket_connect("/ws/analytics") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert snapshot["overview"]["calls_done"] == 1
        assert len(snapshot["timeseries"]) == 14
        time.sleep(0.5)
        client_redis = redis_lib.Redis.from_url(settings.redis_url)
        payload = {
            "seq": 999,
            "type": "call.completed",
            "payload": {"overall_sentiment": 0.5},
            "ts": "2026-12-19T00:00:00+00:00",
        }
        client_redis.publish(ANALYTICS_CHANNEL, json.dumps(payload))
        client_redis.close()
        message = ws.receive_json()
        assert message["type"] == "event"
        assert message["event"]["type"] == "call.completed"


def test_ws_unknown_call_returns_error(client: TestClient):
    with client.websocket_connect("/ws/calls/does-not-exist") as ws:
        message = ws.receive_json()
        assert message == {"type": "error", "error": "call_not_found"}
