"""Call endpoints: ingest, list/search, detail, event log."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Call, CallEvent, Segment
from app.schemas import (
    CallCreate,
    CallDetail,
    CallList,
    CallSummary,
    EventOut,
    EventPage,
    IngestResponse,
    SegmentOut,
)
from app.services.events import event_dict
from app.services.ingest import (
    ALLOWED_AUDIO_EXT,
    MAX_UPLOAD_BYTES,
    IdempotencyConflict,
    QueueUnavailable,
    create_call_from_audio,
    create_call_from_payload,
    enqueue_call,
)

router = APIRouter(prefix="/api", tags=["calls"])


def _response(call: Call, replayed: bool) -> IngestResponse:
    return IngestResponse(
        id=call.id,
        status=call.status,
        replayed=replayed,
        detail_url=f"/api/calls/{call.id}",
        events_url=f"/api/calls/{call.id}/events",
    )


@router.post("/calls", status_code=202, response_model=IngestResponse)
def create_call(payload: CallCreate, response: Response, db: Session = Depends(get_db)):
    try:
        call, replayed = create_call_from_payload(db, payload)
    except IdempotencyConflict as exc:
        raise HTTPException(
            status_code=409, detail={"code": "idempotency_conflict", "message": str(exc)}
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if replayed:
        response.status_code = 200
        return _response(call, True)
    try:
        enqueue_call(call.id)
    except QueueUnavailable as exc:
        raise HTTPException(
            status_code=503, detail={"code": "queue_unavailable", "message": str(exc)}
        ) from None
    db.refresh(call)
    return _response(call, False)


@router.post("/calls/upload", status_code=202, response_model=IngestResponse)
def upload_call(
    response: Response,
    file: UploadFile = File(...),
    external_id: str | None = Form(default=None),
    channel: str = Form(default="voice"),
    agent: str | None = Form(default=None),
    customer: str | None = Form(default=None),
    language: str = Form(default="en"),
    db: Session = Depends(get_db),
):
    """Accept an audio file (voice path) or a ``.txt`` transcript with ``Agent:``/``Customer:`` lines."""
    filename = file.filename or "upload"
    ext = Path(filename).suffix.lower()
    if channel not in ("voice", "chat"):
        raise HTTPException(status_code=422, detail="channel must be 'voice' or 'chat'")
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file too large (50 MB max)")
    try:
        if ext in ALLOWED_AUDIO_EXT:
            call, replayed = create_call_from_audio(
                db,
                filename=filename,
                data=data,
                external_id=external_id,
                channel=channel,
                agent=agent,
                customer=customer,
                language=language,
            )
        elif ext == ".txt":
            try:
                transcript = data.decode("utf-8")
            except UnicodeDecodeError:
                raise HTTPException(status_code=422, detail="transcript must be UTF-8") from None
            payload = CallCreate(
                external_id=external_id,
                channel=channel,
                agent=agent,
                customer=customer,
                language=language,
                transcript=transcript,
            )
            call, replayed = create_call_from_payload(db, payload)
        else:
            raise HTTPException(
                status_code=415,
                detail=f"unsupported file type {ext!r}; upload audio or .txt transcript",
            )
    except IdempotencyConflict as exc:
        raise HTTPException(
            status_code=409, detail={"code": "idempotency_conflict", "message": str(exc)}
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if replayed:
        response.status_code = 200
        return _response(call, True)
    try:
        enqueue_call(call.id)
    except QueueUnavailable as exc:
        raise HTTPException(
            status_code=503, detail={"code": "queue_unavailable", "message": str(exc)}
        ) from None
    db.refresh(call)
    return _response(call, False)


@router.get("/calls", response_model=CallList)
def list_calls(
    status: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Call)
    count_stmt = select(func.count()).select_from(Call)
    if status:
        stmt = stmt.where(Call.status == status)
        count_stmt = count_stmt.where(Call.status == status)
    if q and q.strip():
        tsquery = func.plainto_tsquery("simple", q.strip())
        matched_ids = select(Segment.call_id).where(Segment.tsv.op("@@")(tsquery)).distinct()
        stmt = stmt.where(Call.id.in_(matched_ids))
        count_stmt = count_stmt.where(Call.id.in_(matched_ids))
    total = db.scalar(count_stmt) or 0
    rows = db.scalars(stmt.order_by(Call.created_at.desc()).limit(limit).offset(offset)).all()
    return CallList(
        items=[CallSummary.model_validate(row) for row in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def _get_call_or_404(db: Session, call_id: str) -> Call:
    call = db.scalar(select(Call).where(Call.id == call_id).options(selectinload(Call.segments)))
    if call is None:
        raise HTTPException(status_code=404, detail="call not found")
    return call


@router.get("/calls/{call_id}", response_model=CallDetail)
def get_call(call_id: str, db: Session = Depends(get_db)):
    call = _get_call_or_404(db, call_id)
    summary = CallSummary.model_validate(call).model_dump()
    return CallDetail(**summary, segments=[SegmentOut.model_validate(s) for s in call.segments])


@router.get("/calls/{call_id}/events", response_model=EventPage)
def get_call_events(
    call_id: str,
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=2000),
    db: Session = Depends(get_db),
):
    exists = db.scalar(select(Call.id).where(Call.id == call_id))
    if exists is None:
        raise HTTPException(status_code=404, detail="call not found")
    rows = db.scalars(
        select(CallEvent)
        .where(CallEvent.call_id == call_id, CallEvent.seq > after_seq)
        .order_by(CallEvent.seq)
        .limit(limit)
    ).all()
    events = [EventOut(**event_dict(row)) for row in rows]
    next_seq = events[-1].seq if events else after_seq
    return EventPage(call_id=call_id, events=events, next_seq=next_seq)
