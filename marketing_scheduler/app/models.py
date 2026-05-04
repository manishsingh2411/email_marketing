from __future__ import annotations

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime, ForeignKey
)
from sqlalchemy.orm import relationship

from app.database import Base

IST = ZoneInfo("Asia/Kolkata")


def ist_now():
    return datetime.now(IST)


class AppSetting(Base):
    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(100), unique=True, nullable=False, index=True)
    value = Column(Text, default="")
    is_secret = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=ist_now, onupdate=ist_now)


class EmailTemplate(Base):
    __tablename__ = "email_templates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), unique=True, nullable=False)
    subject = Column(String(500), default="")
    body_html = Column(Text, default="")
    created_at = Column(DateTime, default=ist_now)
    updated_at = Column(DateTime, default=ist_now, onupdate=ist_now)

    campaigns = relationship("Campaign", back_populates="template")


class UploadedImage(Base):
    __tablename__ = "uploaded_images"

    id = Column(Integer, primary_key=True, autoincrement=True)
    original_name = Column(String(300), nullable=False)
    stored_name = Column(String(300), unique=True, nullable=False)
    url = Column(String(500), nullable=False)
    uploaded_at = Column(DateTime, default=ist_now)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    email = Column(String(300), unique=True, nullable=False, index=True)
    tags = Column(String(500), default="")
    created_at = Column(DateTime, default=ist_now)
    is_active = Column(Boolean, default=True)

    recipient_entries = relationship("CampaignRecipient", back_populates="customer")


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(300), nullable=False)
    subject = Column(String(500), default="")
    body_html = Column(Text, default="")
    template_id = Column(Integer, ForeignKey("email_templates.id"), nullable=True)
    status = Column(String(20), default="draft", index=True)
    scheduled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=ist_now)
    completed_at = Column(DateTime, nullable=True)

    template = relationship("EmailTemplate", back_populates="campaigns")
    recipients = relationship("CampaignRecipient", back_populates="campaign", cascade="all, delete-orphan")


class CampaignRecipient(Base):
    __tablename__ = "campaign_recipients"

    id = Column(Integer, primary_key=True, autoincrement=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    status = Column(String(20), default="pending", index=True)
    tracking_id = Column(String(36), unique=True, default=lambda: str(uuid.uuid4()))
    sent_at = Column(DateTime, nullable=True)
    opened_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0)

    campaign = relationship("Campaign", back_populates="recipients")
    customer = relationship("Customer", back_populates="recipient_entries")


# --------------- Automated Campaign Models ---------------

class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(300), nullable=False)
    description = Column(Text, default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=ist_now)
    updated_at = Column(DateTime, default=ist_now, onupdate=ist_now)

    images = relationship(
        "ProductImage", back_populates="product",
        cascade="all, delete-orphan",
        order_by="ProductImage.display_order",
    )
    send_logs = relationship("ProductSendLog", back_populates="product")
    review_sessions = relationship("ReviewSession", back_populates="product")


class ProductImage(Base):
    __tablename__ = "product_images"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    filename = Column(String(300), nullable=False)
    display_order = Column(Integer, default=0)
    uploaded_at = Column(DateTime, default=ist_now)

    product = relationship("Product", back_populates="images")


class ProductSendLog(Base):
    __tablename__ = "product_send_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    segment_tag = Column(String(100), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    sent_at = Column(DateTime, default=ist_now)

    product = relationship("Product", back_populates="send_logs")


class ReviewSession(Base):
    __tablename__ = "review_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_date = Column(DateTime, nullable=False)
    segment_tag = Column(String(100), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    subject = Column(String(500), default="")
    html_content = Column(Text, default="")
    prompt_snapshot = Column(Text, default="")
    # statuses: generation_failed | pending_review | approved | dispatching | dispatched | partially_failed
    status = Column(String(30), default="pending_review", index=True)
    review_token = Column(String(64), unique=True, nullable=True)
    token_expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=ist_now)

    product = relationship("Product", back_populates="review_sessions")
    recipients = relationship(
        "ReviewSessionRecipient", back_populates="session",
        cascade="all, delete-orphan",
    )


class ReviewSessionRecipient(Base):
    __tablename__ = "review_session_recipients"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("review_sessions.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    # statuses: pending | sent | opened | failed
    status = Column(String(20), default="pending", index=True)
    tracking_id = Column(String(36), unique=True, default=lambda: str(uuid.uuid4()))
    sent_at = Column(DateTime, nullable=True)
    opened_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0)

    session = relationship("ReviewSession", back_populates="recipients")
    customer = relationship("Customer")


class CronRunLog(Base):
    __tablename__ = "cron_run_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_date = Column(DateTime, nullable=False, default=ist_now)
    # statuses: running | completed | failed
    status = Column(String(20), default="running", index=True)
    segments_total = Column(Integer, default=0)
    segments_generated = Column(Integer, default=0)
    segments_failed = Column(Integer, default=0)
    error_detail = Column(Text, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    llm_call_logs = relationship("LLMCallLog", back_populates="cron_run")


class LLMCallLog(Base):
    __tablename__ = "llm_call_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cron_run_id = Column(Integer, ForeignKey("cron_run_logs.id"), nullable=True)
    review_session_id = Column(Integer, ForeignKey("review_sessions.id"), nullable=True)
    # call_type: generate | review | sample
    call_type = Column(String(20), nullable=False)
    provider = Column(String(50), default="")
    model = Column(String(100), default="")
    prompt_text = Column(Text, default="")
    response_text = Column(Text, default="")
    tokens_used = Column(Integer, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    # statuses: success | failed
    status = Column(String(20), default="success")
    error_detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=ist_now)

    cron_run = relationship("CronRunLog", back_populates="llm_call_logs")
