from __future__ import annotations
import io
from dataclasses import dataclass, field

import pandas as pd
from email_validator import validate_email, EmailNotValidError
from sqlalchemy.orm import Session

from app.models import Customer


@dataclass
class ParseResult:
    added: int = 0
    skipped: int = 0
    invalid: int = 0
    errors: list[str] = field(default_factory=list)


def _validate_email_address(email: str) -> str | None:
    """Return normalized email or None if invalid."""
    try:
        result = validate_email(email.strip(), check_deliverability=False)
        return result.normalized
    except EmailNotValidError:
        return None


def parse_customer_file(file_bytes: bytes, filename: str, db: Session) -> ParseResult:
    """Parse CSV or XLSX file, validate emails, upsert customers into DB."""
    result = ParseResult()

    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    try:
        if ext == "csv":
            df = pd.read_csv(io.BytesIO(file_bytes))
        elif ext in ("xlsx", "xls"):
            df = pd.read_excel(io.BytesIO(file_bytes))
        else:
            result.errors.append(f"Unsupported file type: .{ext}")
            return result
    except Exception as e:
        result.errors.append(f"Failed to read file: {str(e)}")
        return result

    df.columns = [c.strip().lower() for c in df.columns]

    if "email" not in df.columns:
        result.errors.append("Missing required column: 'email'")
        return result
    if "name" not in df.columns:
        result.errors.append("Missing required column: 'name'")
        return result

    existing_emails = {
        c.email for c in db.query(Customer.email).all()
    }

    for idx, row in df.iterrows():
        raw_email = str(row.get("email", "")).strip()
        name = str(row.get("name", "")).strip()
        tags = str(row.get("tags", "")).strip() if "tags" in df.columns else ""

        if not raw_email or not name:
            result.invalid += 1
            result.errors.append(f"Row {idx + 2}: missing name or email")
            continue

        normalized = _validate_email_address(raw_email)
        if not normalized:
            result.invalid += 1
            result.errors.append(f"Row {idx + 2}: invalid email '{raw_email}'")
            continue

        if normalized in existing_emails:
            result.skipped += 1
            continue

        db.add(Customer(name=name, email=normalized, tags=tags))
        existing_emails.add(normalized)
        result.added += 1

    db.commit()
    return result
