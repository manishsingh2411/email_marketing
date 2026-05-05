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

Create a `.env` file in the project root:

```
DATABASE_URL=sqlite:///./data/marketing.db   # default
SECRET_KEY=<fernet-key>                       # required to persist encrypted SMTP password across restarts
APP_BASE_URL=http://127.0.0.1:8000            # used to build tracking pixel URLs in emails
GEMINI_API_KEY=                               # required for LLM email generation
SENTRY_DSN=                                   # optional — enables error monitoring via Sentry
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

**Important:** After creating or editing `.env`, restart the server — `uvicorn --reload` only watches Python files, not `.env`.

SMTP settings can also be configured via the **Settings** page in the UI; stored encrypted in the DB using Fernet symmetric encryption.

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

### Auto-Campaign Flow

The core flow is fully automated — no manual campaign creation:

1. **Cron job** fires Mon & Thu at 9 AM IST (`scheduler_service._register_auto_campaign_cron`)
2. `campaign_generation_service.run_generation(db)` iterates all customer segments (unique tags)
3. For each segment, picks the next product via round-robin with cooldown (`_pick_next_product`)
4. Calls LLM Generator → LLM Reviewer (two-step pipeline) to produce subject + HTML email
5. Creates a `ReviewSession` with a 48-hour secure token and `ReviewSessionRecipient` rows
6. Emails the owner a summary with review links (`review_service.notify_owner`)
7. Owner reviews at `/review/{token}` — can edit subject/HTML inline, then approves
8. Approval triggers `send_review_session(session_id)` as a background task (batched SMTP send)
9. On successful dispatch, writes `ProductSendLog` to enforce the cooldown window

### LLM Pipeline

Two sequential LLM calls per segment — no concurrency to avoid rate limits:
- **Generator**: produces the initial email draft (`llm_service.generate_email`)
- **Reviewer**: improves grammar, headline, CTA (`llm_service.review_email`)

Provider is configurable (gemini / openai / anthropic) via Settings. API keys:
- Gemini: read from `GEMINI_API_KEY` env var
- OpenAI / Anthropic: stored in DB settings

All LLM calls are logged to `LLMCallLog` table (prompt, response, tokens, latency, status).

### Product Rotation

`_pick_next_product(db, segment_tag, cooldown_weeks)`:
- Queries `ProductSendLog` for products sent to this segment within the cooldown window
- Picks the oldest-sent product not in cooldown; falls back to oldest overall if all are cooling down
- Cooldown period is configurable in Settings (default 3 weeks)

### ReviewSession Lifecycle

`ReviewSession.status` transitions:
```
generation_failed  (LLM call failed — owner notified, no email sent)
pending_review     (awaiting owner approval)
approved           (owner approved — send triggered)
dispatching        (background send in progress)
dispatched         (all recipients sent)
partially_failed   (some recipients failed)
```

When a new cron run fires, existing `pending_review` or `generation_failed` sessions for a segment are deleted and replaced. Sessions in `dispatching` or `dispatched` state are skipped.

### Email Sending

`email_service.send_single_email()` handles each recipient:
1. Injects a 1×1 tracking pixel `<img>` pointing to `/track/{tracking_id}.png`
2. Scans HTML for `<img src="/static/uploads/...">` and converts to inline CID attachments

SMTP uses STARTTLS on port 587. All credential values are stripped of non-ASCII characters before use. Sending is batched (default 50/batch, 1s sleep between batches).

### Open Tracking

`GET /track/{tracking_id}.png` — when an email client loads the pixel, `ReviewSessionRecipient.status` updates from `sent` → `opened` and `opened_at` is recorded. Returns a real 1×1 PNG with `no-cache` headers.

### Settings Encryption

`settings_service.py` manages `AppSetting` rows. The `smtp_password` field (`is_secret=True`) is encrypted with Fernet before storage and decrypted on read. The UI receives masked values (`***xyz`) and only updates the stored value if the submitted value doesn't start with `***`.

### Customer Import

`file_parser.parse_customer_file()` accepts CSV or XLSX uploads. Required columns: `name`, `email`. Optional: `tags` (comma-separated string — each unique tag becomes a segment). Duplicate emails are skipped; invalid emails are reported.

### Error Monitoring

Sentry is integrated in `main.py` with FastAPI and Logging integrations. It activates only when `SENTRY_DSN` is set in `.env`. All unhandled exceptions are captured with full request context.

## Key Files

| File | Purpose |
|---|---|
| `app/models.py` | All SQLAlchemy models |
| `app/schemas.py` | Pydantic request/response schemas |
| `app/config.py` | Env vars and path constants |
| `app/services/llm_service.py` | LLM calls (Gemini/OpenAI/Anthropic), prompt templates |
| `app/services/campaign_generation_service.py` | Cron run logic, segment iteration, product rotation |
| `app/services/review_service.py` | Review session helpers, owner notification email |
| `app/services/scheduler_service.py` | APScheduler setup, cron registration, batched SMTP send |
| `app/services/email_service.py` | SMTP sending with CID image embedding |
| `app/services/settings_service.py` | DB-backed settings with Fernet encryption |
| `app/services/file_parser.py` | CSV/XLSX customer import |
| `app/routers/products.py` | Product CRUD + image upload/reorder |
| `app/routers/auto_campaigns.py` | Cron trigger, run history, sessions, segments, sample generation |
| `app/routers/review.py` | Review session load/edit/approve, customer send history |
| `app/routers/tracking.py` | Email open tracking pixel |
| `app/routers/pages.py` | Jinja2 page routes |
