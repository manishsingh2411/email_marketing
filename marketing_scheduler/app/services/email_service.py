from __future__ import annotations
import re
import uuid
import smtplib
import logging
import mimetypes
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart

from app.config import STATIC_DIR

logger = logging.getLogger(__name__)

UPLOAD_DIR = STATIC_DIR / "uploads"
LOCAL_IMG_RE = re.compile(r'(<img\b[^>]*\bsrc=(["\']))((?:https?://[^"\']+)?/static/uploads/[^"\']+)(\2)')


def _force_ascii(val: str) -> str:
    """Remove ALL non-ASCII characters and strip whitespace."""
    return val.encode("ascii", errors="ignore").decode("ascii").strip()


def _embed_local_images(html: str) -> tuple[str, list[MIMEImage]]:
    """
    Find all <img src="/static/uploads/..."> in the HTML, read the files
    from disk, and replace with CID references. Returns modified HTML and
    a list of MIMEImage attachments to include in the email.
    """
    attachments: list[MIMEImage] = []
    seen: dict[str, str] = {}

    def _replace(match):
        prefix, src_path, suffix = match.group(1), match.group(3), match.group(4)
        if src_path in seen:
            return f'{prefix}cid:{seen[src_path]}{suffix}'

        filename = src_path.split("/")[-1]
        file_path = UPLOAD_DIR / filename
        if not file_path.is_file():
            logger.warning(f"Image not found on disk, skipping CID embed: {file_path}")
            return match.group(0)

        cid = uuid.uuid4().hex
        mime_type, _ = mimetypes.guess_type(str(file_path))
        maintype, subtype = (mime_type or "image/png").split("/", 1)

        with open(file_path, "rb") as f:
            img_data = f.read()

        img_part = MIMEImage(img_data, _subtype=subtype)
        img_part.add_header("Content-ID", f"<{cid}>")
        img_part.add_header("Content-Disposition", "inline", filename=filename)
        attachments.append(img_part)
        seen[src_path] = cid

        return f'{prefix}cid:{cid}{suffix}'

    new_html = LOCAL_IMG_RE.sub(_replace, html)
    return new_html, attachments


def send_single_email(
    smtp_config: dict,
    to_email: str,
    to_name: str,
    subject: str,
    body_html: str,
    tracking_pixel_url: str | None = None,
) -> tuple[bool, str]:
    """
    Send a single email via SMTP.
    Returns (success: bool, error_message: str).
    """
    try:
        host = _force_ascii(smtp_config["host"])
        port = smtp_config["port"]
        user = _force_ascii(smtp_config["user"])
        password = _force_ascii(smtp_config["password"])
        from_addr = _force_ascii(smtp_config.get("from_addr") or user)
        to_addr = _force_ascii(to_email)

        if tracking_pixel_url:
            body_html += f'\n<img src="{tracking_pixel_url}" width="1" height="1" alt="" style="display:none;">'

        body_html, image_attachments = _embed_local_images(body_html)
        logger.info(f"Sending to {to_addr}: {len(image_attachments)} embedded image(s)")

        msg_related = MIMEMultipart("related")
        msg_related["Subject"] = subject
        msg_related["From"] = from_addr
        msg_related["To"] = to_addr

        msg_alt = MIMEMultipart("alternative")
        msg_alt.attach(MIMEText(body_html, "html", "utf-8"))
        msg_related.attach(msg_alt)

        for img_part in image_attachments:
            msg_related.attach(img_part)

        with smtplib.SMTP(host, port, timeout=60) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(user, password)
            server.send_message(msg_related)

        return True, ""
    except smtplib.SMTPRecipientsRefused as e:
        logger.error(f"Recipient refused ({to_addr}): {e}")
        return False, f"Recipient refused: {str(e)}"
    except smtplib.SMTPAuthenticationError:
        logger.error("SMTP authentication failed")
        return False, "SMTP authentication failed"
    except smtplib.SMTPException as e:
        logger.error(f"SMTP error ({to_addr}): {e}")
        return False, f"SMTP error: {str(e)}"
    except Exception as e:
        logger.exception(f"Unexpected error sending to {to_addr}")
        return False, f"Error: {str(e)}"
