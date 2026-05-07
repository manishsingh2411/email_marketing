from __future__ import annotations

import re
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ScheduledRunDate

router = APIRouter(prefix="/api/schedule", tags=["schedule"])

_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")


class ScheduleSaveRequest(BaseModel):
    month: str        # "YYYY-MM"
    dates: list[str]  # ["YYYY-MM-DD", ...]
    send_time: str    # "HH:MM"


@router.get("")
def get_schedule(month: str, db: Session = Depends(get_db)):
    """Return all scheduled dates for a month (YYYY-MM)."""
    if not _MONTH_RE.match(month):
        raise HTTPException(status_code=400, detail="month must be YYYY-MM")
    rows = (
        db.query(ScheduledRunDate)
        .filter(ScheduledRunDate.scheduled_date.like(f"{month}-%"))
        .order_by(ScheduledRunDate.scheduled_date)
        .all()
    )
    return [
        {"date": r.scheduled_date, "send_time": r.send_time, "status": r.status}
        for r in rows
    ]


@router.get("/upcoming")
def get_upcoming(db: Session = Depends(get_db)):
    """Return all pending scheduled dates from today onward."""
    from datetime import date
    today = date.today().strftime("%Y-%m-%d")
    rows = (
        db.query(ScheduledRunDate)
        .filter(
            ScheduledRunDate.scheduled_date >= today,
            ScheduledRunDate.status == "pending",
        )
        .order_by(ScheduledRunDate.scheduled_date)
        .limit(60)
        .all()
    )
    return [{"date": r.scheduled_date, "send_time": r.send_time} for r in rows]


@router.post("")
def save_schedule(data: ScheduleSaveRequest, db: Session = Depends(get_db)):
    """Replace all pending dates for a month with the new selection."""
    if not _MONTH_RE.match(data.month):
        raise HTTPException(status_code=400, detail="month must be YYYY-MM")
    if not _TIME_RE.match(data.send_time):
        raise HTTPException(status_code=400, detail="send_time must be HH:MM")
    for d in data.dates:
        if not _DATE_RE.match(d) or not d.startswith(data.month):
            raise HTTPException(status_code=400, detail=f"Invalid date: {d}")

    # Delete only pending dates for this month (keep triggered/skipped for history)
    pending = (
        db.query(ScheduledRunDate)
        .filter(
            ScheduledRunDate.scheduled_date.like(f"{data.month}-%"),
            ScheduledRunDate.status == "pending",
        )
        .all()
    )
    for row in pending:
        db.delete(row)
    db.flush()

    for date_str in data.dates:
        db.add(ScheduledRunDate(
            scheduled_date=date_str,
            send_time=data.send_time,
            status="pending",
        ))
    db.commit()
    return {"status": "ok", "saved": len(data.dates)}
