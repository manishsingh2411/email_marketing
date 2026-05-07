import os
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from app.models import AppSetting
from app import config

import re

_fernet = None


def _clean(value: str) -> str:
    """Strip invisible/non-ASCII whitespace characters that sneak in via copy-paste."""
    return re.sub(r'[\xa0\u200b\u200c\u200d\ufeff]', '', value).strip()

DEFAULTS = {
    # SMTP
    "smtp_host": ("", False),
    "smtp_port": ("587", False),
    "smtp_user": ("", False),
    "smtp_password": ("", True),
    "smtp_from": ("", False),
    "batch_size": ("50", False),
    "retry_max": ("2", False),
    # Owner
    "owner_email": ("", False),
    "owner_name": ("", False),
    "owner_email_2": ("", False),
    "owner_name_2": ("", False),
    # LLM
    "llm_generator_provider": ("gemini", False),
    "llm_generator_model": ("gemini-2.0-flash", False),
    "llm_reviewer_provider": ("gemini", False),
    "llm_reviewer_model": ("gemini-1.5-pro", False),
    "product_cooldown_weeks": ("3", False),
    "llm_system_prompt": ("", False),
    "llm_generate_prompt_template": ("", False),
    "llm_review_prompt_template": ("", False),
    # LLM API Keys (stored encrypted; Gemini key lives in .env)
    "openai_api_key": ("", True),
    "anthropic_api_key": ("", True),
    "groq_api_key": ("", True),
}


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        key = config.SECRET_KEY
        if key:
            try:
                _fernet = Fernet(key.encode() if isinstance(key, str) else key)
                return _fernet
            except Exception:
                print(
                    f"[ERROR] SECRET_KEY in .env is not a valid Fernet key (got: {repr(key[:20])}...).\n"
                    f"        Generating a temporary key — encrypted settings will NOT persist across restarts.\n"
                    f"        Fix: replace SECRET_KEY in .env with a proper key:\n"
                    f"        SECRET_KEY={Fernet.generate_key().decode()}"
                )
        else:
            print(
                f"[WARNING] No SECRET_KEY in .env — generating a temporary one.\n"
                f"        Add to .env to persist encrypted settings:\n"
                f"        SECRET_KEY={Fernet.generate_key().decode()}"
            )
        key = Fernet.generate_key().decode()
        config.SECRET_KEY = key
        _fernet = Fernet(key.encode())
    return _fernet


def encrypt_value(plain: str) -> str:
    return _get_fernet().encrypt(plain.encode()).decode()


def decrypt_value(token: str) -> str:
    try:
        return _get_fernet().decrypt(token.encode()).decode()
    except Exception:
        return ""


def seed_defaults(db: Session):
    """Insert default setting rows if they don't exist yet."""
    for key, (default_val, is_secret) in DEFAULTS.items():
        existing = db.query(AppSetting).filter(AppSetting.key == key).first()
        if not existing:
            env_val = {
                "smtp_host": config.SMTP_HOST,
                "smtp_port": str(config.SMTP_PORT),
                "smtp_user": config.SMTP_USER,
                "smtp_password": config.SMTP_PASSWORD,
                "smtp_from": config.SMTP_FROM,
            }.get(key, default_val)

            stored = encrypt_value(env_val) if is_secret and env_val else env_val
            db.add(AppSetting(key=key, value=stored, is_secret=is_secret))
    db.commit()


def get_all_settings(db: Session) -> dict:
    """Return all settings as a dict. Secret values are decrypted."""
    settings = {}
    for row in db.query(AppSetting).all():
        if row.is_secret and row.value:
            settings[row.key] = decrypt_value(row.value)
        else:
            settings[row.key] = row.value or ""
    return settings


def get_all_settings_masked(db: Session) -> dict:
    """Return all settings with secrets masked for the UI."""
    settings = {}
    for row in db.query(AppSetting).all():
        if row.is_secret and row.value:
            decrypted = decrypt_value(row.value)
            settings[row.key] = "***" + decrypted[-3:] if len(decrypted) > 3 else "***"
        else:
            settings[row.key] = row.value or ""
    return settings


def update_settings(db: Session, data: dict):
    """Update multiple settings. Encrypts secrets automatically."""
    for key, value in data.items():
        if key not in DEFAULTS:
            continue
        _, is_secret = DEFAULTS[key]
        row = db.query(AppSetting).filter(AppSetting.key == key).first()
        if not row:
            row = AppSetting(key=key, is_secret=is_secret)
            db.add(row)

        cleaned = _clean(str(value))
        if is_secret:
            if cleaned and not cleaned.startswith("***"):
                row.value = encrypt_value(cleaned)
            # empty submission = keep existing value unchanged
        else:
            row.value = cleaned
    db.commit()


def get_smtp_config(db: Session) -> dict:
    """Get SMTP settings ready for use by the email service."""
    s = get_all_settings(db)
    return {
        "host": _clean(s.get("smtp_host", "")),
        "port": int(s.get("smtp_port", "587")),
        "user": _clean(s.get("smtp_user", "")),
        "password": _clean(s.get("smtp_password", "")),
        "from_addr": _clean(s.get("smtp_from", "")),
    }
