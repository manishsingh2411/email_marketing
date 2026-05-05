from fastapi import APIRouter, Request, Depends
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import TEMPLATE_DIR
from app.database import get_db
from app.models import EmailTemplate, Campaign
from app.services import settings_service

router = APIRouter()
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(
        request, "dashboard.html",
        {"page_title": "Dashboard"},
    )


@router.get("/customers")
def customers_page(request: Request):
    return templates.TemplateResponse(
        request, "customers.html",
        {"page_title": "Customers"},
    )


@router.get("/customers/{customer_id}")
def customer_detail_page(customer_id: int, request: Request):
    return templates.TemplateResponse(
        request, "customer_detail.html",
        {"page_title": "Customer History", "customer_id": customer_id},
    )


@router.get("/review/{token}")
def review_session_page(token: str, request: Request):
    return templates.TemplateResponse(
        request, "review_session.html",
        {"page_title": "Review Email", "review_token": token},
    )


@router.get("/templates")
def template_list_page(request: Request):
    return templates.TemplateResponse(
        request, "template_list.html",
        {"page_title": "Email Templates"},
    )


@router.get("/templates/new")
def template_new_page(request: Request):
    return templates.TemplateResponse(
        request, "template_editor.html",
        {"page_title": "New Template", "template": None},
    )


@router.get("/templates/{template_id}/edit")
def template_edit_page(template_id: int, request: Request, db: Session = Depends(get_db)):
    tmpl = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not tmpl:
        return templates.TemplateResponse(
            request, "template_list.html",
            {"page_title": "Email Templates"},
        )
    return templates.TemplateResponse(
        request, "template_editor.html",
        {"page_title": f"Edit: {tmpl.name}", "template": tmpl},
    )


@router.get("/campaigns/new")
def campaign_new_page(request: Request):
    return templates.TemplateResponse(
        request, "campaign_form.html",
        {"page_title": "New Campaign", "campaign": None},
    )


@router.get("/campaigns/{campaign_id}")
def campaign_detail_page(campaign_id: int, request: Request, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        return templates.TemplateResponse(
            request, "dashboard.html",
            {"page_title": "Dashboard"},
        )
    return templates.TemplateResponse(
        request, "campaign_detail.html",
        {"page_title": campaign.name, "campaign": campaign},
    )


@router.get("/campaigns/{campaign_id}/edit")
def campaign_edit_page(campaign_id: int, request: Request, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        return templates.TemplateResponse(
            request, "dashboard.html",
            {"page_title": "Dashboard"},
        )
    return templates.TemplateResponse(
        request, "campaign_form.html",
        {"page_title": f"Edit: {campaign.name}", "campaign": campaign},
    )


@router.get("/prompt-config")
def prompt_config_page(request: Request):
    return templates.TemplateResponse(
        request, "prompt_config.html",
        {"page_title": "Prompt & LLM Config"},
    )


@router.get("/products")
def products_page(request: Request):
    return templates.TemplateResponse(
        request, "products.html",
        {"page_title": "Products"},
    )


@router.get("/products/{product_id}")
def product_detail_page(product_id: int, request: Request):
    return templates.TemplateResponse(
        request, "product_detail.html",
        {"page_title": "Product", "product_id": product_id},
    )


@router.get("/images")
def images_page(request: Request):
    return templates.TemplateResponse(
        request, "image_gallery.html",
        {"page_title": "Image Gallery"},
    )


@router.get("/settings")
def settings_page(request: Request, db: Session = Depends(get_db)):
    settings = settings_service.get_all_settings_masked(db)
    return templates.TemplateResponse(
        request, "settings.html",
        {"page_title": "Settings", "settings": settings},
    )
