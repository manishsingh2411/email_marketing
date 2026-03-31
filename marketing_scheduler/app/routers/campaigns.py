from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models import Campaign, CampaignRecipient, Customer, EmailTemplate, IST
from app.schemas import (
    CampaignCreate, CampaignOut, CampaignSchedule, CampaignStats, RecipientOut,
)
from app.services.scheduler_service import schedule_campaign_job, cancel_campaign_job

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])


@router.post("", response_model=CampaignOut)
def create_campaign(data: CampaignCreate, db: Session = Depends(get_db)):
    subject = data.subject
    body_html = data.body_html

    if data.template_id:
        tmpl = db.query(EmailTemplate).filter(EmailTemplate.id == data.template_id).first()
        if not tmpl:
            raise HTTPException(status_code=404, detail="Template not found")
        if not subject:
            subject = tmpl.subject
        if not body_html:
            body_html = tmpl.body_html

    campaign = Campaign(
        name=data.name,
        subject=subject,
        body_html=body_html,
        template_id=data.template_id,
        status="draft",
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


@router.get("", response_model=list[CampaignOut])
def list_campaigns(db: Session = Depends(get_db)):
    return db.query(Campaign).order_by(Campaign.created_at.desc()).all()


@router.get("/{campaign_id}", response_model=CampaignOut)
def get_campaign(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.get("/{campaign_id}/stats", response_model=CampaignStats)
def get_campaign_stats(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    rows = (
        db.query(CampaignRecipient.status, func.count(CampaignRecipient.id))
        .filter(CampaignRecipient.campaign_id == campaign_id)
        .group_by(CampaignRecipient.status)
        .all()
    )
    counts = dict(rows)
    total = sum(counts.values())
    return CampaignStats(
        total=total,
        pending=counts.get("pending", 0),
        sent=counts.get("sent", 0),
        failed=counts.get("failed", 0),
        opened=counts.get("opened", 0),
    )


@router.get("/{campaign_id}/recipients", response_model=list[RecipientOut])
def get_campaign_recipients(
    campaign_id: int,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    recs = (
        db.query(CampaignRecipient)
        .filter(CampaignRecipient.campaign_id == campaign_id)
        .offset((page - 1) * size)
        .limit(size)
        .all()
    )
    result = []
    for r in recs:
        cust = db.query(Customer).filter(Customer.id == r.customer_id).first()
        result.append(RecipientOut(
            id=r.id,
            customer_id=r.customer_id,
            customer_name=cust.name if cust else "",
            customer_email=cust.email if cust else "",
            status=r.status,
            sent_at=r.sent_at,
            opened_at=r.opened_at,
            error_message=r.error_message,
        ))
    return result


@router.post("/{campaign_id}/schedule")
def schedule_campaign(campaign_id: int, data: CampaignSchedule, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status not in ("draft", "scheduled"):
        raise HTTPException(status_code=400, detail=f"Cannot schedule a campaign with status '{campaign.status}'")

    now = datetime.now(IST)
    sched = data.scheduled_at.replace(tzinfo=IST) if data.scheduled_at.tzinfo is None else data.scheduled_at.astimezone(IST)
    if sched <= now:
        raise HTTPException(status_code=400, detail="Scheduled time must be in the future")
    if sched > now + timedelta(days=7):
        raise HTTPException(status_code=400, detail="Cannot schedule more than 7 days in advance")

    customers_q = db.query(Customer).filter(Customer.is_active == True)  # noqa: E712
    if data.tag_filter:
        customers_q = customers_q.filter(Customer.tags.contains(data.tag_filter))
    customers = customers_q.all()

    if not customers:
        raise HTTPException(status_code=400, detail="No matching customers found")

    existing_ids = {
        r.customer_id for r in
        db.query(CampaignRecipient.customer_id)
        .filter(CampaignRecipient.campaign_id == campaign_id)
        .all()
    }

    added = 0
    for cust in customers:
        if cust.id not in existing_ids:
            db.add(CampaignRecipient(campaign_id=campaign_id, customer_id=cust.id))
            added += 1

    campaign.scheduled_at = sched
    campaign.status = "scheduled"
    db.commit()

    schedule_campaign_job(campaign_id, sched)

    return {
        "status": "ok",
        "message": f"Campaign scheduled for {sched.strftime('%d/%m/%Y %H:%M IST')}",
        "recipients_added": added,
        "total_recipients": len(existing_ids) + added,
    }


@router.post("/{campaign_id}/send-now")
def send_now(
    campaign_id: int,
    tag_filter: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Assign recipients and trigger sending immediately (within ~10 seconds)."""
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status not in ("draft", "scheduled"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot send a campaign with status '{campaign.status}'",
        )

    customers_q = db.query(Customer).filter(Customer.is_active == True)  # noqa: E712
    if tag_filter:
        customers_q = customers_q.filter(Customer.tags.contains(tag_filter))
    customers = customers_q.all()

    if not customers:
        raise HTTPException(status_code=400, detail="No matching customers found")

    existing_ids = {
        r.customer_id
        for r in db.query(CampaignRecipient.customer_id)
        .filter(CampaignRecipient.campaign_id == campaign_id)
        .all()
    }

    added = 0
    for cust in customers:
        if cust.id not in existing_ids:
            db.add(CampaignRecipient(campaign_id=campaign_id, customer_id=cust.id))
            added += 1

    now = datetime.now(IST)
    run_at = now + timedelta(seconds=10)
    campaign.scheduled_at = now
    campaign.status = "scheduled"
    db.commit()

    schedule_campaign_job(campaign_id, run_at)

    return {
        "status": "ok",
        "message": "Campaign will start sending in a few seconds",
        "recipients_added": added,
        "total_recipients": len(existing_ids) + added,
    }


@router.post("/{campaign_id}/cancel")
def cancel_campaign(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status != "scheduled":
        raise HTTPException(status_code=400, detail="Only scheduled campaigns can be cancelled")

    cancel_campaign_job(campaign_id)
    campaign.status = "draft"
    campaign.scheduled_at = None
    db.commit()
    return {"status": "ok", "message": "Campaign cancelled and returned to draft"}


@router.post("/{campaign_id}/retry")
def retry_failed(campaign_id: int, db: Session = Depends(get_db)):
    """Reset all failed recipients back to pending and re-schedule."""
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status not in ("completed", "failed"):
        raise HTTPException(status_code=400, detail="Can only retry completed or failed campaigns")

    settings = db.query(Campaign).first()  # just checking DB is alive
    from app.services.settings_service import get_all_settings
    all_settings = get_all_settings(db)
    max_retries = int(all_settings.get("retry_max", "2"))

    failed_recipients = (
        db.query(CampaignRecipient)
        .filter(
            CampaignRecipient.campaign_id == campaign_id,
            CampaignRecipient.status == "failed",
            CampaignRecipient.retry_count < max_retries,
        )
        .all()
    )

    if not failed_recipients:
        raise HTTPException(status_code=400, detail="No retryable failed recipients found")

    for r in failed_recipients:
        r.status = "pending"
        r.error_message = None
        r.retry_count += 1
    db.commit()

    now = datetime.now(IST)
    run_at = now + timedelta(minutes=1)
    campaign.status = "scheduled"
    campaign.scheduled_at = run_at
    db.commit()

    schedule_campaign_job(campaign_id, run_at)

    return {
        "status": "ok",
        "message": f"Retrying {len(failed_recipients)} failed recipients in ~1 minute",
        "retry_count": len(failed_recipients),
    }


@router.put("/{campaign_id}", response_model=CampaignOut)
def update_campaign(campaign_id: int, data: CampaignCreate, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status not in ("draft",):
        raise HTTPException(status_code=400, detail="Only draft campaigns can be edited")

    campaign.name = data.name
    campaign.subject = data.subject
    campaign.body_html = data.body_html
    if data.template_id:
        campaign.template_id = data.template_id
    db.commit()
    db.refresh(campaign)
    return campaign
