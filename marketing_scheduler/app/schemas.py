from __future__ import annotations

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
    # SMTP
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    batch_size: int = 50
    retry_max: int = 2
    # Owner
    owner_email: str = ""
    owner_name: str = ""
    owner_email_2: str = ""
    owner_name_2: str = ""
    # LLM
    llm_generator_provider: str = "gemini"
    llm_generator_model: str = "gemini-2.0-flash"
    llm_reviewer_provider: str = "gemini"
    llm_reviewer_model: str = "gemini-1.5-pro"
    product_cooldown_weeks: int = 3
    llm_system_prompt: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    groq_api_key: str = ""
    llm_generate_prompt_template: str = ""
    llm_review_prompt_template: str = ""


class SmtpTestRequest(BaseModel):
    recipient_email: EmailStr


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


# --------------- Products ---------------

class ProductImageOut(BaseModel):
    id: int
    product_id: int
    filename: str
    display_order: int
    url: str = ""

    class Config:
        from_attributes = True


class ProductCreate(BaseModel):
    name: str
    description: str = ""
    consulting_url: str = ""


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    consulting_url: Optional[str] = None
    is_active: Optional[bool] = None


class ProductOut(BaseModel):
    id: int
    name: str
    description: str
    consulting_url: str = ""
    is_active: bool
    created_at: datetime
    updated_at: datetime
    images: list[ProductImageOut] = []
    segments: list[str] = []

    class Config:
        from_attributes = True
