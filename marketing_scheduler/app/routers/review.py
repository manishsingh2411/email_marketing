from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ReviewSession, Customer
from app.services import review_service
from app.services.scheduler_service import send_review_session

router = APIRouter(prefix="/api/review", tags=["review"])


class ContentUpdate(BaseModel):
    subject: str
    html_content: str


@router.get("/{token}")
def get_review_session(token: str, db: Session = Depends(get_db)):
    session = review_service.get_session_by_token(db, token)
    valid, reason = review_service.validate_token(session)
    if not valid:
        raise HTTPException(status_code=404, detail=reason)

    product = session.product
    return {
        "id": session.id,
        "segment_tag": session.segment_tag,
        "product_name": product.name if product else "",
        "product_description": product.description if product else "",
        "subject": session.subject,
        "html_content": session.html_content,
        "status": session.status,
        "recipient_count": len(session.recipients),
        "token_expires_at": session.token_expires_at,
        "created_at": session.created_at,
    }


@router.put("/{token}")
def update_review_session(token: str, data: ContentUpdate, db: Session = Depends(get_db)):
    session = review_service.get_session_by_token(db, token)
    valid, reason = review_service.validate_token(session)
    if not valid:
        raise HTTPException(status_code=400, detail=reason)
    review_service.update_session_content(db, session, data.subject, data.html_content)
    return {"status": "ok", "message": "Content saved"}


@router.post("/{token}/approve")
def approve_session(token: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    session = review_service.get_session_by_token(db, token)
    valid, reason = review_service.validate_token(session)
    if not valid:
        raise HTTPException(status_code=400, detail=reason)
    review_service.approve_session(db, session)
    background_tasks.add_task(send_review_session, session.id)
    return {"status": "ok", "message": f"Approved. Emails will be dispatched to {len(session.recipients)} recipients shortly."}


@router.get("/customer/{customer_id}/history")
def customer_send_history(customer_id: int, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    history = review_service.get_customer_send_history(db, customer_id)
    return {"customer": {"id": customer.id, "name": customer.name, "email": customer.email, "tags": customer.tags}, "history": history}
