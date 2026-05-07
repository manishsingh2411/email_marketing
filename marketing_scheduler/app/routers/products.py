from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from PIL import Image as PILImage
from sqlalchemy.orm import Session

from app.config import UPLOAD_DIR
from app.database import get_db
from app.models import Product, ProductImage, SegmentProductMap
from app.schemas import ProductCreate, ProductOut, ProductUpdate, ProductImageOut

router = APIRouter(prefix="/api/products", tags=["products"])

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_SIZE_MB = 5


def _save_product_image(file_bytes: bytes, original_name: str) -> str:
    ext = original_name.lower().rsplit(".", 1)[-1] if "." in original_name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported type: .{ext}")
    if len(file_bytes) > MAX_SIZE_MB * 1024 * 1024:
        raise ValueError(f"File too large. Max {MAX_SIZE_MB}MB")

    stored_name = f"{uuid.uuid4().hex}.{ext}"
    file_path = UPLOAD_DIR / stored_name
    file_path.write_bytes(file_bytes)

    try:
        img = PILImage.open(file_path)
        img.verify()
    except Exception:
        file_path.unlink(missing_ok=True)
        raise ValueError("Invalid image file")

    return stored_name


def _product_image_out(img: ProductImage) -> ProductImageOut:
    return ProductImageOut(
        id=img.id,
        product_id=img.product_id,
        filename=img.filename,
        display_order=img.display_order,
        url=f"/static/uploads/{img.filename}",
    )


@router.get("", response_model=list[ProductOut])
def list_products(db: Session = Depends(get_db)):
    products = db.query(Product).filter(Product.is_active == True).order_by(Product.created_at.desc()).all()  # noqa: E712
    all_maps = db.query(SegmentProductMap).all()
    segments_by_product: dict[int, list[str]] = {}
    for m in all_maps:
        segments_by_product.setdefault(m.product_id, []).append(m.segment_tag)
    result = []
    for p in products:
        out = ProductOut.model_validate(p)
        out.images = [_product_image_out(img) for img in p.images]
        out.segments = sorted(segments_by_product.get(p.id, []))
        result.append(out)
    return result


@router.post("", response_model=ProductOut)
def create_product(data: ProductCreate, db: Session = Depends(get_db)):
    if not data.name.strip():
        raise HTTPException(status_code=400, detail="Product name is required")
    product = Product(name=data.name.strip(), description=data.description.strip(), consulting_url=data.consulting_url.strip())
    db.add(product)
    db.commit()
    db.refresh(product)
    out = ProductOut.model_validate(product)
    out.images = []
    return out


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    out = ProductOut.model_validate(product)
    out.images = [_product_image_out(img) for img in product.images]
    out.segments = sorted(m.segment_tag for m in product.segment_maps)
    return out


@router.put("/{product_id}", response_model=ProductOut)
def update_product(product_id: int, data: ProductUpdate, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if data.name is not None:
        product.name = data.name.strip()
    if data.description is not None:
        product.description = data.description.strip()
    if data.consulting_url is not None:
        product.consulting_url = data.consulting_url.strip()
    if data.is_active is not None:
        product.is_active = data.is_active
    db.commit()
    db.refresh(product)
    out = ProductOut.model_validate(product)
    out.images = [_product_image_out(img) for img in product.images]
    return out


@router.delete("/{product_id}")
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product.is_active = False
    db.commit()
    return {"status": "ok", "message": f"Product '{product.name}' deactivated"}


@router.post("/{product_id}/images", response_model=ProductImageOut)
async def upload_product_image(
    product_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    contents = await file.read()
    try:
        stored_name = _save_product_image(contents, file.filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    max_order = max((img.display_order for img in product.images), default=-1)
    img = ProductImage(
        product_id=product_id,
        filename=stored_name,
        display_order=max_order + 1,
    )
    db.add(img)
    db.commit()
    db.refresh(img)
    return _product_image_out(img)


@router.put("/{product_id}/images/{image_id}/order")
def reorder_image(product_id: int, image_id: int, direction: str, db: Session = Depends(get_db)):
    if direction not in ("up", "down"):
        raise HTTPException(status_code=400, detail="direction must be 'up' or 'down'")

    images = (
        db.query(ProductImage)
        .filter(ProductImage.product_id == product_id)
        .order_by(ProductImage.display_order)
        .all()
    )
    idx = next((i for i, img in enumerate(images) if img.id == image_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Image not found")

    swap_idx = idx - 1 if direction == "up" else idx + 1
    if swap_idx < 0 or swap_idx >= len(images):
        return {"status": "ok", "message": "Already at boundary"}

    images[idx].display_order, images[swap_idx].display_order = (
        images[swap_idx].display_order,
        images[idx].display_order,
    )
    db.commit()
    return {"status": "ok"}


@router.get("/{product_id}/segments")
def get_product_segments(product_id: int, db: Session = Depends(get_db)):
    """Return segment tags mapped to this product."""
    maps = db.query(SegmentProductMap).filter(SegmentProductMap.product_id == product_id).all()
    return [m.segment_tag for m in maps]


@router.put("/{product_id}/segments")
def set_product_segments(product_id: int, data: dict, db: Session = Depends(get_db)):
    """Replace all segment mappings for this product."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    segments = data.get("segments", [])
    db.query(SegmentProductMap).filter(SegmentProductMap.product_id == product_id).delete()
    for tag in segments:
        tag = tag.strip()
        if tag:
            db.add(SegmentProductMap(segment_tag=tag, product_id=product_id))
    db.commit()
    return {"status": "ok", "segments": segments}


@router.delete("/{product_id}/images/{image_id}")
def delete_product_image(product_id: int, image_id: int, db: Session = Depends(get_db)):
    img = db.query(ProductImage).filter(
        ProductImage.id == image_id,
        ProductImage.product_id == product_id,
    ).first()
    if not img:
        raise HTTPException(status_code=404, detail="Image not found")

    file_path = UPLOAD_DIR / img.filename
    file_path.unlink(missing_ok=True)

    db.delete(img)
    db.commit()
    return {"status": "ok", "message": "Image deleted"}
