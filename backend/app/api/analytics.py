"""Aggregated analytics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import OverviewOut, TimeseriesOut
from app.services.analytics import get_overview, get_timeseries

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview", response_model=OverviewOut)
def overview(db: Session = Depends(get_db)):
    return get_overview(db)


@router.get("/timeseries", response_model=TimeseriesOut)
def timeseries(days: int = Query(default=14, ge=1, le=90), db: Session = Depends(get_db)):
    return TimeseriesOut(days=days, points=get_timeseries(db, days))
