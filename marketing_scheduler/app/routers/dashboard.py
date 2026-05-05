from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models import Customer, ReviewSessionRecipient

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):
    total_customers = db.query(Customer).filter(Customer.is_active == True).count()  # noqa: E712

    rows = (
        db.query(ReviewSessionRecipient.status, func.count(ReviewSessionRecipient.id))
        .group_by(ReviewSessionRecipient.status)
        .all()
    )
    counts = dict(rows)

    return {
        "total_customers": total_customers,
        "total_sent": counts.get("sent", 0) + counts.get("opened", 0),
        "total_failed": counts.get("failed", 0),
        "total_opened": counts.get("opened", 0),
    }
