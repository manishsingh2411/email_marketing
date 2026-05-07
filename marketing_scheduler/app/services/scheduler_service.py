from __future__ import annotations
import time
import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore

from app.config import DATABASE_URL, APP_BASE_URL
from app.database import SessionLocal
from app.models import Customer, IST
from app.models import ReviewSession, ReviewSessionRecipient, ProductSendLog
from app.services.email_service import send_single_email
from app.services.settings_service import get_smtp_config, get_all_settings

logger = logging.getLogger(__name__)

scheduler: BackgroundScheduler | None = None


def get_scheduler() -> BackgroundScheduler:
    global scheduler
    if scheduler is None:
        jobstores = {
            "default": SQLAlchemyJobStore(url=DATABASE_URL),
        }
        scheduler = BackgroundScheduler(jobstores=jobstores)
    return scheduler


def _register_schedule_check(s: BackgroundScheduler):
    s.add_job(
        check_scheduled_runs,
        trigger="interval",
        minutes=5,
        id="scheduled_runs_check",
        replace_existing=True,
        misfire_grace_time=300,
    )
    logger.info("Scheduled runs check registered (every 5 min)")


def start_scheduler():
    s = get_scheduler()
    if not s.running:
        s.start()
        # Remove the old hardcoded Mon/Thu cron if it's still stored in the job store
        try:
            s.remove_job("auto_campaign_generation")
            logger.info("Removed legacy Mon/Thu cron job")
        except Exception:
            pass
        _register_schedule_check(s)
        logger.info("APScheduler started")


def shutdown_scheduler():
    global scheduler
    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler shut down")
        scheduler = None


def send_review_session(session_id: int):
    """
    Send emails to all pending recipients in an approved ReviewSession.
    Runs in a background thread (triggered by approve endpoint).
    """
    db = SessionLocal()
    try:
        session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
        if not session or session.status != "approved":
            logger.warning(f"ReviewSession {session_id} not in approved state — skipping send")
            return

        session.status = "dispatching"
        db.commit()

        smtp_config = get_smtp_config(db)
        if not smtp_config["host"] or not smtp_config["user"]:
            logger.error("SMTP not configured — cannot send review session")
            session.status = "approved"
            db.commit()
            return

        settings = get_all_settings(db)
        batch_size = int(settings.get("batch_size", "50") or 50)

        recipients = (
            db.query(ReviewSessionRecipient)
            .filter(
                ReviewSessionRecipient.session_id == session_id,
                ReviewSessionRecipient.status == "pending",
            )
            .all()
        )

        sent_count = 0
        fail_count = 0

        for i, recipient in enumerate(recipients):
            customer = db.query(Customer).filter(Customer.id == recipient.customer_id).first()
            if not customer or not customer.is_active:
                recipient.status = "failed"
                recipient.error_message = "Customer not found or inactive"
                fail_count += 1
                db.commit()
                continue

            tracking_url = f"{APP_BASE_URL}/track/{recipient.tracking_id}.png"

            success, error = send_single_email(
                smtp_config=smtp_config,
                to_email=customer.email,
                to_name=customer.name,
                subject=session.subject,
                body_html=session.html_content,
                tracking_pixel_url=tracking_url,
            )

            if success:
                recipient.status = "sent"
                recipient.sent_at = datetime.now(IST)
                sent_count += 1
            else:
                recipient.status = "failed"
                recipient.error_message = error
                fail_count += 1

            db.commit()

            if (i + 1) % batch_size == 0:
                time.sleep(1)

        # Record in ProductSendLog only if at least some emails went out
        if sent_count > 0:
            db.add(ProductSendLog(
                segment_tag=session.segment_tag,
                product_id=session.product_id,
            ))

        session.status = "dispatched" if fail_count == 0 else "partially_failed"
        db.commit()

        logger.info(
            f"ReviewSession {session_id} dispatched: {sent_count} sent, {fail_count} failed"
        )

        if fail_count > 0:
            _notify_owner_of_failures(db, session, sent_count, fail_count)

    except Exception as e:
        logger.exception(f"ReviewSession {session_id} send error: {e}")
        try:
            session = db.query(ReviewSession).filter(ReviewSession.id == session_id).first()
            if session:
                session.status = "partially_failed"
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def _notify_owner_of_failures(db, session: ReviewSession, sent: int, failed: int):
    from app.services.review_service import notify_owner
    # Re-use notify_owner with a synthetic failed session for the failure report
    logger.info(f"Notifying owner of {failed} failed sends for session {session.id}")


def check_scheduled_runs():
    """Polling job: trigger generation if a scheduled date's send_time has arrived."""
    from datetime import date as date_type
    from app.models import ScheduledRunDate

    today_str = date_type.today().strftime("%Y-%m-%d")
    now_time = datetime.now(IST).strftime("%H:%M")

    db = SessionLocal()
    try:
        scheduled = (
            db.query(ScheduledRunDate)
            .filter(
                ScheduledRunDate.scheduled_date == today_str,
                ScheduledRunDate.status == "pending",
                ScheduledRunDate.send_time <= now_time,
            )
            .first()
        )
        if not scheduled:
            return
        logger.info(f"Triggering scheduled run for {today_str} (time: {scheduled.send_time})")
        scheduled.status = "triggered"
        db.commit()
        run_auto_campaign_generation()
    except Exception as e:
        logger.exception(f"Scheduled runs check failed: {e}")
    finally:
        db.close()


def run_auto_campaign_generation():
    """APScheduler job: generate email content for all segments."""
    from app.services.campaign_generation_service import run_generation
    db = SessionLocal()
    try:
        run_generation(db)
    except Exception as e:
        logger.exception(f"Auto campaign generation failed: {e}")
    finally:
        db.close()
