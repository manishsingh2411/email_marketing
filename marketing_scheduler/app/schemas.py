from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr


# --------------- Settings ---------------

class SettingOut(BaseModel):
    key: str
    value: str
    is_secret: bool

    class Config:
        from_attributes = True


class SettingsUpdate(BaseModel):
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    batch_size: int = 50
    retry_max: int = 2


class SmtpTestRequest(BaseModel):
    recipient_email: EmailStr


# --------------- Email Templates ---------------

class TemplateCreate(BaseModel):
    name: str
    subject: str = ""
    body_html: str = ""


class TemplateUpdate(BaseModel):
    name: Optional[str] = None
    subject: Optional[str] = None
    body_html: Optional[str] = None


class TemplateOut(BaseModel):
    id: int
    name: str
    subject: str
    body_html: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# --------------- Images ---------------

class ImageOut(BaseModel):
    id: int
    original_name: str
    stored_name: str
    url: str
    uploaded_at: datetime

    class Config:
        from_attributes = True


# --------------- Customers ---------------

class CustomerOut(BaseModel):
    id: int
    name: str
    email: str
    tags: str
    created_at: datetime
    is_active: bool

    class Config:
        from_attributes = True


class UploadResult(BaseModel):
    added: int
    skipped: int
    invalid: int
    errors: list[str] = []


# --------------- Campaigns ---------------

class CampaignCreate(BaseModel):
    name: str
    subject: str = ""
    body_html: str = ""
    template_id: Optional[int] = None


class CampaignSchedule(BaseModel):
    scheduled_at: datetime
    tag_filter: Optional[str] = None


class CampaignOut(BaseModel):
    id: int
    name: str
    subject: str
    body_html: str
    template_id: Optional[int]
    status: str
    scheduled_at: Optional[datetime]
    created_at: datetime
    completed_at: Optional[datetime]

    class Config:
        from_attributes = True


class RecipientOut(BaseModel):
    id: int
    customer_id: int
    customer_name: str = ""
    customer_email: str = ""
    status: str
    sent_at: Optional[datetime]
    opened_at: Optional[datetime]
    error_message: Optional[str]


class CampaignStats(BaseModel):
    total: int = 0
    pending: int = 0
    sent: int = 0
    failed: int = 0
    opened: int = 0
