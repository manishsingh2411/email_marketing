from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CronRunLog, ReviewSession
from app.services import campaign_generation_service

router = APIRouter(prefix="/api/auto-campaigns", tags=["auto-campaigns"])


class SampleRequest(BaseModel):
    product_id: int
    segment_tag: str


@router.post("/run")
def trigger_run(background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Manually trigger a generation run (runs in background)."""
    def _run():
        from app.database import SessionLocal
        _db = SessionLocal()
        try:
            campaign_generation_service.run_generation(_db)
        finally:
            _db.close()

    background_tasks.add_task(_run)
    return {"status": "ok", "message": "Generation run started in background"}


@router.get("/runs")
def list_runs(limit: int = 20, db: Session = Depends(get_db)):
    runs = (
        db.query(CronRunLog)
        .order_by(CronRunLog.run_date.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "run_date": r.run_date,
            "status": r.status,
            "segments_total": r.segments_total,
            "segments_generated": r.segments_generated,
            "segments_failed": r.segments_failed,
            "completed_at": r.completed_at,
        }
        for r in runs
    ]


@router.get("/sessions")
def list_sessions(db: Session = Depends(get_db)):
    sessions = (
        db.query(ReviewSession)
        .order_by(ReviewSession.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": s.id,
            "segment_tag": s.segment_tag,
            "product_id": s.product_id,
            "subject": s.subject,
            "status": s.status,
            "recipient_count": len(s.recipients),
            "review_token": s.review_token,
            "token_expires_at": s.token_expires_at,
            "created_at": s.created_at,
        }
        for s in sessions
    ]


@router.post("/sample")
def generate_sample(data: SampleRequest, db: Session = Depends(get_db)):
    """Generate a sample email for the prompt config preview page."""
    if not data.segment_tag.strip():
        raise HTTPException(status_code=400, detail="segment_tag is required")
    try:
        result = campaign_generation_service.generate_sample(
            db, data.product_id, data.segment_tag.strip(),
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")
