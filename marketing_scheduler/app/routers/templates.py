from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EmailTemplate
from app.schemas import TemplateCreate, TemplateUpdate, TemplateOut

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.post("", response_model=TemplateOut)
def create_template(data: TemplateCreate, db: Session = Depends(get_db)):
    existing = db.query(EmailTemplate).filter(EmailTemplate.name == data.name).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Template named '{data.name}' already exists")

    tmpl = EmailTemplate(name=data.name, subject=data.subject, body_html=data.body_html)
    db.add(tmpl)
    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.get("", response_model=list[TemplateOut])
def list_templates(db: Session = Depends(get_db)):
    return db.query(EmailTemplate).order_by(EmailTemplate.updated_at.desc()).all()


@router.get("/{template_id}", response_model=TemplateOut)
def get_template(template_id: int, db: Session = Depends(get_db)):
    tmpl = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found")
    return tmpl


@router.put("/{template_id}", response_model=TemplateOut)
def update_template(template_id: int, data: TemplateUpdate, db: Session = Depends(get_db)):
    tmpl = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found")

    if data.name is not None:
        dup = db.query(EmailTemplate).filter(
            EmailTemplate.name == data.name, EmailTemplate.id != template_id
        ).first()
        if dup:
            raise HTTPException(status_code=400, detail=f"Template named '{data.name}' already exists")
        tmpl.name = data.name
    if data.subject is not None:
        tmpl.subject = data.subject
    if data.body_html is not None:
        tmpl.body_html = data.body_html

    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.delete("/{template_id}")
def delete_template(template_id: int, db: Session = Depends(get_db)):
    tmpl = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found")
    db.delete(tmpl)
    db.commit()
    return {"status": "ok", "message": f"Template '{tmpl.name}' deleted"}
