from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models import Campaign, CampaignRecipient

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):
    total_campaigns = db.query(Campaign).count()

    rows = (
        db.query(CampaignRecipient.status, func.count(CampaignRecipient.id))
        .group_by(CampaignRecipient.status)
        .all()
    )
    counts = dict(rows)

    return {
        "total_campaigns": total_campaigns,
        "total_sent": counts.get("sent", 0) + counts.get("opened", 0),
        "total_failed": counts.get("failed", 0),
        "total_opened": counts.get("opened", 0),
        "total_pending": counts.get("pending", 0),
    }
