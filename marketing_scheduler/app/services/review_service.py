from __future__ import annotations

import logging
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import smtplib

from sqlalchemy.orm import Session

from app.models import ReviewSession, ReviewSessionRecipient, Customer, IST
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


def notify_owner(db: Session, sessions: list[ReviewSession]) -> bool:
    """Send a notification email to the owner listing all pending review sessions."""
    settings = settings_service.get_smtp_config(db)
    all_settings = settings_service.get_all_settings(db)

    owner_email = all_settings.get("owner_email", "").strip()
    owner_name = all_settings.get("owner_name", "Owner").strip() or "Owner"

    if not owner_email:
        logger.warning("Owner email not configured — skipping notification")
        return False
    if not settings["host"] or not settings["user"]:
        logger.warning("SMTP not configured — skipping owner notification")
        return False

    base_url = config.APP_BASE_URL.rstrip("/")

    pending = [s for s in sessions if s.status == "pending_review" and s.review_token]
    failed = [s for s in sessions if s.status == "generation_failed"]

    rows_pending = "".join(
        f"""<tr>
            <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">{s.segment_tag}</td>
            <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">{s.product.name if s.product else ''}</td>
            <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">{len(s.recipients)} recipients</td>
            <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">
                <a href="{base_url}/review/{s.review_token}" style="color:#2563eb;">Review →</a>
            </td>
        </tr>"""
        for s in pending
    )

    rows_failed = "".join(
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
        {rows_failed}
    </table>
    """ if failed else ""

    html = f"""
    <div style="font-family:sans-serif;max-width:600px;margin:0 auto;padding:24px;">
        <h2 style="color:#1f2937;">MailScheduler — Review Ready</h2>
        <p>Hi {owner_name},</p>
        <p>{len(pending)} email batch(es) are ready for your review. Please review and approve each one to send to your customers.</p>

        <h3 style="color:#374151;">Pending Review ({len(pending)})</h3>
        <table style="width:100%;border-collapse:collapse;font-size:14px;">
            <tr style="background:#f3f4f6;">
                <th style="padding:8px 12px;text-align:left;">Segment</th>
                <th style="padding:8px 12px;text-align:left;">Product</th>
                <th style="padding:8px 12px;text-align:left;">Recipients</th>
                <th style="padding:8px 12px;text-align:left;">Action</th>
            </tr>
            {rows_pending}
        </table>

        {failed_section}

        <p style="margin-top:24px;color:#6b7280;font-size:13px;">
            Review links expire in 48 hours. You can also view all pending sessions in the
            <a href="{base_url}">MailScheduler dashboard</a>.
        </p>
    </div>
    """

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"MailScheduler — {len(pending)} batch(es) ready for review"
        msg["From"] = settings["from_addr"] or settings["user"]
        msg["To"] = owner_email
        msg.attach(MIMEText(html, "html", "utf-8"))

        with smtplib.SMTP(settings["host"], settings["port"], timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(settings["user"], settings["password"])
            server.send_message(msg)

        logger.info(f"Owner notification sent to {owner_email}")
        return True
    except Exception as e:
        logger.error(f"Failed to send owner notification: {e}")
        return False
