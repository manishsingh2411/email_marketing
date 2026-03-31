import uuid
from datetime import datetime, timezone, timedelta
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
