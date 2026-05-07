from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CronRunLog, ReviewSession, LLMCallLog
from app.services import campaign_generation_service

router = APIRouter(prefix="/api/auto-campaigns", tags=["auto-campaigns"])


class SampleRequest(BaseModel):
    product_id: int
    segment_tag: str


class SendTestRequest(BaseModel):
    to_email: str
    subject: str
    html: str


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
            "review_token": r.review_token,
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


@router.delete("/sessions/{session_id}")
def delete_session(session_id: int, db: Session = Depends(get_db)):
    session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.status in ("dispatching", "approved"):
        raise HTTPException(status_code=400, detail="Cannot delete an active session")
    db.delete(session)
    db.commit()
    return {"status": "ok"}


@router.get("/segments")
def list_segments(db: Session = Depends(get_db)):
    """Return all unique segment tags derived from active customers."""
    from app.services.campaign_generation_service import _get_all_segments
    return _get_all_segments(db)


@router.post("/sample/send-test")
def send_test_email(data: SendTestRequest, db: Session = Depends(get_db)):
    """Send generated sample email to a test address to verify rendering."""
    from app.services import settings_service, email_service
    settings = settings_service.get_all_settings(db)
    smtp_config = {
        "host": settings.get("smtp_host", ""),
        "port": int(settings.get("smtp_port", 587) or 587),
        "user": settings.get("smtp_user", ""),
        "password": settings.get("smtp_password", ""),
        "from_addr": settings.get("smtp_from", ""),
    }
    if not smtp_config["host"] or not smtp_config["user"]:
        raise HTTPException(status_code=400, detail="SMTP is not configured. Go to Settings to set it up.")
    import time
    start = time.time()
    success, error = email_service.send_single_email(
        smtp_config=smtp_config,
        to_email=data.to_email,
        to_name=data.to_email,
        subject=data.subject,
        body_html=data.html,
    )
    latency_ms = int((time.time() - start) * 1000)

    log = LLMCallLog(
        call_type="send_test",
        provider="smtp",
        model=smtp_config["host"],
        prompt_text=f"To: {data.to_email}\nSubject: {data.subject}",
        response_text="Email delivered successfully." if success else error,
        latency_ms=latency_ms,
        status="success" if success else "failed",
        error_detail=error if not success else None,
    )
    db.add(log)
    db.commit()

    if not success:
        raise HTTPException(status_code=500, detail=error)
    return {"status": "ok", "message": f"Test email sent to {data.to_email}"}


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
