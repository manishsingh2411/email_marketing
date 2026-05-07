import re
import smtplib
import traceback
from email.mime.text import MIMEText

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import SettingsUpdate, SmtpTestRequest
from app.services import settings_service

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _force_ascii(val: str) -> str:
    """Remove ALL non-ASCII characters and strip whitespace."""
    return val.encode("ascii", errors="ignore").decode("ascii").strip()


@router.get("/prompt-defaults")
def get_prompt_defaults():
    from app.services.llm_service import GENERATE_PROMPT_TEMPLATE, REVIEW_PROMPT_TEMPLATE
    return {
        "generate": GENERATE_PROMPT_TEMPLATE,
        "review": REVIEW_PROMPT_TEMPLATE,
    }


@router.get("")
def get_settings(db: Session = Depends(get_db)):
    return settings_service.get_all_settings_masked(db)


@router.post("")
def save_settings(data: SettingsUpdate, db: Session = Depends(get_db)):
    settings_service.update_settings(db, data.model_dump(exclude_unset=True))
    return {"status": "ok", "message": "Settings saved successfully"}


@router.post("/test-smtp")
def test_smtp(data: SmtpTestRequest, db: Session = Depends(get_db)):
    cfg = settings_service.get_smtp_config(db)

    host = _force_ascii(cfg["host"])
    port = cfg["port"]
    user = _force_ascii(cfg["user"])
    password = _force_ascii(cfg["password"])
    from_addr = _force_ascii(cfg["from_addr"] or cfg["user"])
    to_email = _force_ascii(str(data.recipient_email))

    if not host or not user:
        raise HTTPException(status_code=400, detail="SMTP not configured. Save settings first.")

    try:
        msg = MIMEText(
            "This is a test email from MailScheduler. Your SMTP settings are working!",
            "plain",
            "utf-8",
        )
        msg["Subject"] = "MailScheduler - SMTP Test"
        msg["From"] = from_addr
        msg["To"] = to_email

        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(msg)

        return {"status": "ok", "message": f"Test email sent to {to_email}"}
    except Exception as e:
        tb = traceback.format_exc()
        detail = f"{str(e)}\n\nDebug info:\n  host={repr(host)}\n  user={repr(user)}\n  from={repr(from_addr)}\n  to={repr(to_email)}"
        raise HTTPException(status_code=400, detail=detail)
