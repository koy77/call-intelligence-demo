"""Aggregate queries behind the dashboard (REST endpoints and WS snapshot share these)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Call, CallTopic
from app.schemas import OverviewOut, TimeseriesPoint, TopicCount


def get_overview(session: Session) -> OverviewOut:
    total = session.scalar(select(func.count()).select_from(Call)) or 0
    by_status = {
        status: int(count)
        for status, count in session.execute(
            select(Call.status, func.count()).group_by(Call.status)
        ).all()
    }
    done = by_status.get("done", 0)
    today_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    calls_today = (
        session.scalar(select(func.count()).select_from(Call).where(Call.created_at >= today_start))
        or 0
    )
    avg_sent, avg_ms, avg_talk, negative = session.execute(
        select(
            func.avg(Call.overall_sentiment),
            func.avg(Call.processing_ms),
            func.avg(Call.talk_ratio_agent),
            func.sum(case((Call.overall_sentiment <= -0.2, 1), else_=0)),
        ).where(Call.status == "done")
    ).one()
    topic_rows = session.execute(
        select(
            CallTopic.topic,
            func.count(CallTopic.call_id),
            func.sum(CallTopic.mentions),
        )
        .join(Call, Call.id == CallTopic.call_id)
        .where(Call.status == "done")
        .group_by(CallTopic.topic)
        .order_by(func.count(CallTopic.call_id).desc(), CallTopic.topic)
        .limit(8)
    ).all()
    return OverviewOut(
        calls_total=int(total),
        calls_done=int(done),
        calls_today=int(calls_today),
        avg_sentiment=round(float(avg_sent), 3) if avg_sent is not None else None,
        negative_share=(
            round(float(negative) / done, 4)
            if done and negative is not None
            else (0.0 if done else None)
        ),
        avg_processing_ms=round(float(avg_ms), 1) if avg_ms is not None else None,
        avg_talk_ratio=round(float(avg_talk), 3) if avg_talk is not None else None,
        by_status=by_status,
        top_topics=[
            TopicCount(topic=topic, calls=int(count), mentions=int(mentions or 0))
            for topic, count, mentions in topic_rows
        ],
    )


def get_timeseries(session: Session, days: int = 14) -> list[TimeseriesPoint]:
    days = max(1, min(int(days), 90))
    start = (datetime.now(UTC) - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    rows = session.execute(
        select(
            func.date_trunc("day", Call.finished_at).label("day"),
            func.count(),
            func.avg(Call.overall_sentiment),
            func.sum(case((Call.overall_sentiment <= -0.2, 1), else_=0)),
        )
        .where(Call.status == "done", Call.finished_at >= start)
        .group_by("day")
        .order_by("day")
    ).all()
    by_day = {row[0].date().isoformat(): row for row in rows if row[0] is not None}
    points: list[TimeseriesPoint] = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).date().isoformat()
        row = by_day.get(day)
        if row is None:
            points.append(
                TimeseriesPoint(date=day, calls=0, avg_sentiment=None, negative_share=None)
            )
            continue
        count = int(row[1])
        points.append(
            TimeseriesPoint(
                date=day,
                calls=count,
                avg_sentiment=round(float(row[2]), 3) if row[2] is not None else None,
                negative_share=round(float(row[3] or 0) / count, 4) if count else None,
            )
        )
    return points
