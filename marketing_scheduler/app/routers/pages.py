from __future__ import annotations

from fastapi import APIRouter, Request, Depends
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import TEMPLATE_DIR
from app.database import get_db
from app.services import settings_service

router = APIRouter()
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


@router.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(request, "dashboard.html", {"page_title": "Dashboard"})


@router.get("/customers")
def customers_page(request: Request):
    return templates.TemplateResponse(request, "customers.html", {"page_title": "Customers"})


@router.get("/customers/{customer_id}")
def customer_detail_page(customer_id: int, request: Request):
    return templates.TemplateResponse(
        request, "customer_detail.html",
        {"page_title": "Customer History", "customer_id": customer_id},
    )


@router.get("/products")
def products_page(request: Request):
    return templates.TemplateResponse(request, "products.html", {"page_title": "Products"})


@router.get("/products/{product_id}")
def product_detail_page(product_id: int, request: Request):
    return templates.TemplateResponse(
        request, "product_detail.html",
        {"page_title": "Product", "product_id": product_id},
    )


@router.get("/prompt-config")
def prompt_config_page(request: Request):
    return templates.TemplateResponse(request, "prompt_config.html", {"page_title": "LLM Config"})


@router.get("/review/run/{token}")
def review_run_page(token: str, request: Request):
    return templates.TemplateResponse(
        request, "review_run.html",
        {"page_title": "Review Campaigns", "run_token": token},
    )


@router.get("/review/{token}")
def review_session_page(token: str, request: Request):
    return templates.TemplateResponse(
        request, "review_session.html",
        {"page_title": "Review Email", "review_token": token},
    )


@router.get("/settings")
def settings_page(request: Request, db: Session = Depends(get_db)):
    settings = settings_service.get_all_settings_masked(db)
    return templates.TemplateResponse(
        request, "settings.html",
        {"page_title": "Settings", "settings": settings},
    )


@router.get("/logs")
def logs_page(request: Request):
    return templates.TemplateResponse(request, "logs.html", {"page_title": "LLM Logs"})


@router.get("/schedule")
def schedule_page(request: Request):
    return templates.TemplateResponse(request, "schedule.html", {"page_title": "Campaign Schedule"})
