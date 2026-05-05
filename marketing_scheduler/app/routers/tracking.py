from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import STATIC_DIR
from app.database import get_db
from app.models import CampaignRecipient, ReviewSessionRecipient, IST

router = APIRouter(tags=["tracking"])

PIXEL_PATH = STATIC_DIR / "tracking_pixel.png"


@router.get("/track/{tracking_id}.png")
def track_open(tracking_id: str, db: Session = Depends(get_db)):
    """
    Tracking pixel endpoint. When an email client loads this image,
    we record the open event.
    """
    recipient = (
        db.query(CampaignRecipient)
        .filter(CampaignRecipient.tracking_id == tracking_id)
        .first()
    )
    if recipient and recipient.status in ("sent", "pending"):
        recipient.status = "opened"
        recipient.opened_at = datetime.now(IST)
        db.commit()
    else:
        auto_recipient = (
            db.query(ReviewSessionRecipient)
            .filter(ReviewSessionRecipient.tracking_id == tracking_id)
            .first()
        )
        if auto_recipient and auto_recipient.status == "sent":
            auto_recipient.status = "opened"
            auto_recipient.opened_at = datetime.now(IST)
            db.commit()

    return FileResponse(
        str(PIXEL_PATH),
        media_type="image/png",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
        },
    )
