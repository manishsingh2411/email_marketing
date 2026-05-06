from typing import Optional

from email_validator import validate_email, EmailNotValidError
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Customer
from app.schemas import CustomerOut, UploadResult
from app.services.file_parser import parse_customer_file

router = APIRouter(prefix="/api/customers", tags=["customers"])


class CustomerCreate(BaseModel):
    name: str
    email: str
    tags: str = ""


class CustomerUpdate(BaseModel):
    name: str
    tags: str = ""


@router.post("", response_model=CustomerOut)
def add_customer(data: CustomerCreate, db: Session = Depends(get_db)):
    name = data.name.strip()
    email_raw = data.email.strip()
    tags = data.tags.strip()

    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    if not email_raw:
        raise HTTPException(status_code=400, detail="Email is required")

    try:
        result = validate_email(email_raw, check_deliverability=False)
        email_clean = result.normalized
    except EmailNotValidError as e:
        raise HTTPException(status_code=400, detail=f"Invalid email: {str(e)}")

    existing = db.query(Customer).filter(Customer.email == email_clean).first()
    if existing:
        if existing.is_active:
            raise HTTPException(status_code=400, detail=f"Customer with email '{email_clean}' already exists")
        existing.is_active = True
        existing.name = name
        existing.tags = tags
        db.commit()
        db.refresh(existing)
        return existing

    customer = Customer(name=name, email=email_clean, tags=tags)
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


@router.post("/upload", response_model=UploadResult)
async def upload_customers(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    ext = file.filename.lower().rsplit(".", 1)[-1] if "." in file.filename else ""
    if ext not in ("csv", "xlsx", "xls"):
        raise HTTPException(status_code=400, detail="Only .csv and .xlsx files are supported")

    contents = await file.read()
    result = parse_customer_file(contents, file.filename, db)
    return result


@router.get("", response_model=list[CustomerOut])
def list_customers(
    tag: Optional[str] = Query(None, description="Filter by tag"),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(Customer).filter(Customer.is_active == True)  # noqa: E712
    if tag:
        q = q.filter(Customer.tags.contains(tag))
    customers = q.order_by(Customer.created_at.desc()).offset((page - 1) * size).limit(size).all()
    return customers


@router.get("/count")
def customer_count(db: Session = Depends(get_db)):
    total = db.query(Customer).filter(Customer.is_active == True).count()  # noqa: E712
    return {"count": total}


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.id == customer_id, Customer.is_active == True).first()  # noqa: E712
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(customer_id: int, data: CustomerUpdate, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.id == customer_id, Customer.is_active == True).first()  # noqa: E712
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    customer.name = data.name.strip()
    customer.tags = data.tags.strip()
    db.commit()
    db.refresh(customer)
    return customer


@router.delete("/{customer_id}")
def delete_customer(customer_id: int, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    customer.is_active = False
    db.commit()
    return {"status": "ok", "message": f"Customer '{customer.name}' deactivated"}
