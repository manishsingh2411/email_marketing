from __future__ import annotations

import logging
from datetime import datetime
from sqlalchemy.orm import Session

from app.models import ReviewSession, ReviewSessionRecipient, Customer, CronRunLog, IST
from app.services import settings_service
from app import config

logger = logging.getLogger(__name__)


def get_session_by_token(db: Session, token: str) -> ReviewSession | None:
    return db.query(ReviewSession).filter(ReviewSession.review_token == token).first()


def validate_token(session: ReviewSession | None) -> tuple[bool, str]:
    """Returns (is_valid, error_reason)."""
    if not session:
        return False, "Review link not found or has expired."
    if session.status in ("dispatching", "dispatched"):
        return False, "This batch has already been sent."
    if session.status == "generation_failed":
        return False, "Email generation failed for this batch. A new run will retry."
    if session.token_expires_at:
        expires = session.token_expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=IST)
        if datetime.now(IST) > expires:
            return False, "This review link has expired. A new cron run will generate a fresh one."
    return True, ""


def update_session_content(db: Session, session: ReviewSession, subject: str, html_content: str) -> None:
    session.subject = subject.strip()
    session.html_content = html_content
    db.commit()


def approve_session(db: Session, session: ReviewSession) -> None:
    session.status = "approved"
    db.commit()
    logger.info(f"ReviewSession {session.id} (segment='{session.segment_tag}') approved")


def get_customer_send_history(db: Session, customer_id: int) -> list[dict]:
    recipients = (
        db.query(ReviewSessionRecipient)
        .filter(ReviewSessionRecipient.customer_id == customer_id)
        .order_by(ReviewSessionRecipient.sent_at.desc())
        .all()
    )
    result = []
    for r in recipients:
        session = r.session
        result.append({
            "session_id": session.id,
            "segment_tag": session.segment_tag,
            "product_id": session.product_id,
            "product_name": session.product.name if session.product else "",
            "status": r.status,
            "sent_at": r.sent_at,
            "opened_at": r.opened_at,
            "error_message": r.error_message,
        })
    return result


def get_run_by_token(db: Session, token: str) -> CronRunLog | None:
    return db.query(CronRunLog).filter(CronRunLog.review_token == token).first()


def validate_run_token(run: CronRunLog | None) -> tuple[bool, str]:
    if not run:
        return False, "Review link not found or has expired."
    if run.token_expires_at:
        expires = run.token_expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=IST)
        if datetime.now(IST) > expires:
            return False, "This review link has expired."
    return True, ""


def notify_owner(db: Session, cron_run: CronRunLog) -> bool:
    """Send a single notification email to the owner with one review link for the whole run."""
    all_settings = settings_service.get_all_settings(db)
    smtp_config = settings_service.get_smtp_config(db)

    owner_email = all_settings.get("owner_email", "").strip()
    owner_name = all_settings.get("owner_name", "Owner").strip() or "Owner"
    owner_email_2 = all_settings.get("owner_email_2", "").strip()
    owner_name_2 = all_settings.get("owner_name_2", "").strip() or owner_name

    if not owner_email:
        logger.warning("Owner email not configured — skipping notification")
        return False
    if not smtp_config["host"] or not smtp_config["user"]:
        logger.warning("SMTP not configured — skipping owner notification")
        return False

    base_url = config.APP_BASE_URL.rstrip("/")
    review_url = f"{base_url}/review/run/{cron_run.review_token}"

    sessions = (
        db.query(ReviewSession)
        .filter(ReviewSession.run_date >= cron_run.run_date)
        .all()
    )
    pending = [s for s in sessions if s.status == "pending_review"]
    failed = [s for s in sessions if s.status == "generation_failed"]

    rows_pending = "".join(
        f"""<tr>
            <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">{s.segment_tag}</td>
            <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">{s.product.name if s.product else ''}</td>
            <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">{len(s.recipients)} recipients</td>
        </tr>"""
        for s in pending
    )

    failed_rows = "".join(
        f"""<tr>
            <td style="padding:8px 12px;border-bottom:1px solid #fecaca;color:#dc2626;">{s.segment_tag}</td>
            <td style="padding:8px 12px;border-bottom:1px solid #fecaca;color:#dc2626;">Generation failed</td>
        </tr>"""
        for s in failed
    )

    failed_section = f"""
    <h3 style="color:#dc2626;margin-top:24px;">Failed Segments ({len(failed)})</h3>
    <table style="width:100%;border-collapse:collapse;font-size:14px;background:#fef2f2;">
        <tr style="background:#fecaca;"><th style="padding:8px 12px;text-align:left;">Segment</th><th style="padding:8px 12px;text-align:left;">Reason</th></tr>
        {failed_rows}
    </table>""" if failed else ""

    html = f"""
    <div style="font-family:sans-serif;max-width:600px;margin:0 auto;padding:24px;">
        <h2 style="color:#1f2937;">MailScheduler - Review Ready</h2>
        <p>Hi {owner_name},</p>
        <p>{len(pending)} email batch(es) are ready for your review.</p>

        <table style="width:100%;border-collapse:collapse;font-size:14px;">
            <tr style="background:#f3f4f6;">
                <th style="padding:8px 12px;text-align:left;">Segment</th>
                <th style="padding:8px 12px;text-align:left;">Product</th>
                <th style="padding:8px 12px;text-align:left;">Recipients</th>
            </tr>
            {rows_pending}
        </table>

        {failed_section}

        <div style="margin-top:24px;text-align:center;">
            <a href="{review_url}"
               style="background:#4f46e5;color:#fff;padding:12px 28px;border-radius:6px;text-decoration:none;font-weight:600;font-size:15px;">
                Review &amp; Approve All
            </a>
        </div>

        <p style="margin-top:24px;color:#6b7280;font-size:13px;">
            Link expires in 48 hours.
        </p>
    </div>
    """

    from app.services.email_service import send_single_email
    subject = f"MailScheduler - {len(pending)} batch(es) ready for review"

    recipients = [(owner_email, owner_name)]
    if owner_email_2:
        recipients.append((owner_email_2, owner_name_2))

    overall_success = True
    for to_email, to_name in recipients:
        success, error = send_single_email(
            smtp_config=smtp_config,
            to_email=to_email,
            to_name=to_name,
            subject=subject,
            body_html=html,
        )
        if success:
            logger.info(f"Owner notification sent to {to_email}")
        else:
            logger.error(f"Failed to send owner notification to {to_email}: {error}")
            overall_success = False
    return overall_success
