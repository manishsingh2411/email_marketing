from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import LLMCallLog

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("/llm")
def list_llm_logs(
    limit: int = 50,
    call_type: str = "",
    status: str = "",
    db: Session = Depends(get_db),
):
    q = db.query(LLMCallLog).order_by(LLMCallLog.id.desc())
    if call_type:
        q = q.filter(LLMCallLog.call_type == call_type)
    if status:
        q = q.filter(LLMCallLog.status == status)
    logs = q.limit(limit).all()
    return [
        {
            "id": l.id,
            "call_type": l.call_type,
            "provider": l.provider,
            "model": l.model,
            "tokens_used": l.tokens_used,
            "latency_ms": l.latency_ms,
            "status": l.status,
            "error_detail": l.error_detail,
            "prompt_text": l.prompt_text,
            "response_text": l.response_text,
            "cron_run_id": l.cron_run_id,
            "review_session_id": l.review_session_id,
            "created_at": l.created_at,
        }
        for l in logs
    ]
