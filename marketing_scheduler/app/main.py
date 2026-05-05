import logging
from contextlib import asynccontextmanager

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%d/%m/%Y %H:%M:%S",
)

from app.config import STATIC_DIR, SENTRY_DSN

if SENTRY_DSN:
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[
            FastApiIntegration(),
            LoggingIntegration(level=logging.WARNING, event_level=logging.ERROR),
        ],
        traces_sample_rate=0.1,
    )
from app.database import init_db, SessionLocal
from app.routers import pages
from app.routers import settings as settings_router
from app.routers import customers as customers_router
from app.routers import templates as templates_router
from app.routers import images as images_router
from app.routers import campaigns as campaigns_router
from app.routers import tracking as tracking_router
from app.routers import dashboard as dashboard_router
from app.routers import products as products_router
from app.routers import auto_campaigns as auto_campaigns_router
from app.routers import review as review_router
from app.services import settings_service
from app.services.scheduler_service import start_scheduler, shutdown_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        settings_service.seed_defaults(db)
    finally:
        db.close()
    start_scheduler()
    yield
    shutdown_scheduler()


app = FastAPI(
    title="Email Marketing Scheduler",
    description="Simple email marketing and scheduling system for MSMEs",
    version="0.1.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(pages.router)
app.include_router(settings_router.router)
app.include_router(customers_router.router)
app.include_router(templates_router.router)
app.include_router(images_router.router)
app.include_router(campaigns_router.router)
app.include_router(tracking_router.router)
app.include_router(dashboard_router.router)
app.include_router(products_router.router)
app.include_router(auto_campaigns_router.router)
app.include_router(review_router.router)
