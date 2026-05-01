# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Project

```bash
# Activate virtual environment
source msme_venv/bin/activate

# Start development server (auto-reload on file changes)
uvicorn app.main:app --reload

# Or without activating venv
msme_venv/bin/uvicorn app.main:app --reload
```

App runs at **http://localhost:8000**. Interactive API docs at **http://localhost:8000/docs**.

## Environment Configuration

Copy and configure a `.env` file in the project root. Key variables:

```
DATABASE_URL=sqlite:///./data/marketing.db   # default
SECRET_KEY=<fernet-key>                       # required to persist encrypted SMTP password across restarts
APP_BASE_URL=http://127.0.0.1:8000            # used to build tracking pixel URLs in emails
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
```

`SECRET_KEY` must be a valid Fernet key (base64-encoded 32 bytes). If omitted, a temporary key is generated on each start — this causes stored encrypted settings (SMTP password) to become unreadable after restart. Generate one with:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

SMTP settings can also be configured via the **Settings** page in the UI; they are stored encrypted in the DB using Fernet symmetric encryption (`settings_service.py`).

## Architecture

### Request Flow

```
Browser / API client
  → FastAPI routers (app/routers/)
    → Service layer (app/services/)
      → SQLAlchemy ORM (app/models.py)
        → SQLite (data/marketing.db)
```

The app is a server-rendered + REST hybrid: `routers/pages.py` serves Jinja2 HTML pages (`app/templates/`), while all other routers expose JSON APIs consumed by vanilla JS in the templates.

### Scheduler

APScheduler (`BackgroundScheduler`) is started on app startup in `lifespan()` (`main.py`). Jobs are persisted in the SQLite DB via `SQLAlchemyJobStore`, so scheduled campaigns survive restarts.

- `scheduler_service.schedule_campaign_job(campaign_id, run_date)` — registers a `date` trigger job
- The job calls `send_campaign(campaign_id)` which runs in a background thread
- Sending is batched: every `batch_size` (default 50) emails, the thread sleeps 1 second to avoid SMTP rate limits

### Campaign Lifecycle

`Campaign.status` transitions:
```
draft → scheduled → sending → completed
                            → failed
```

Campaigns can only be edited in `draft`. Scheduling or "Send Now" assigns `CampaignRecipient` rows (one per active customer, optionally filtered by tag) and fires the APScheduler job. "Send Now" schedules 10 seconds in the future.

### Email Sending

`email_service.send_single_email()` handles each recipient. Before sending:
1. Injects a 1×1 tracking pixel `<img>` pointing to `/track/{tracking_id}.png`
2. Scans HTML for `<img src="/static/uploads/...">` and converts them to inline CID attachments (so images render without external URLs)

SMTP uses STARTTLS on port 587. All SMTP credential values are stripped of non-ASCII characters before use.

### Open Tracking

`GET /track/{tracking_id}.png` — when an email client loads the pixel, `CampaignRecipient.status` is updated from `sent` → `opened` and `opened_at` is recorded. Returns a real 1×1 PNG with `no-cache` headers.

### Settings Encryption

`settings_service.py` manages `AppSetting` rows. The `smtp_password` field (`is_secret=True`) is encrypted with Fernet before storage and decrypted on read. The UI receives masked values (`***xyz`) and only updates the stored value if the submitted value doesn't start with `***`.

### Customer Import

`file_parser.parse_customer_file()` accepts CSV or XLSX uploads. Required columns: `name`, `email`. Optional: `tags` (comma-separated string, used for campaign audience filtering). Duplicate emails are skipped (no update); invalid emails are reported.

### Key Files

| File | Purpose |
|---|---|
| `app/models.py` | All SQLAlchemy models |
| `app/schemas.py` | All Pydantic request/response schemas |
| `app/config.py` | Env vars and path constants |
| `app/services/scheduler_service.py` | APScheduler setup and campaign send job |
| `app/services/email_service.py` | SMTP sending with CID image embedding |
| `app/services/settings_service.py` | DB-backed settings with Fernet encryption |
| `app/services/file_parser.py` | CSV/XLSX customer import |
| `app/routers/campaigns.py` | Full campaign CRUD + schedule/send/cancel/retry |
| `app/routers/tracking.py` | Email open tracking pixel |
