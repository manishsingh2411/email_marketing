from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import UploadedImage
from app.schemas import ImageOut
from app.services import image_service

router = APIRouter(prefix="/api/images", tags=["images"])


@router.post("/upload", response_model=ImageOut)
async def upload_image(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")
    contents = await file.read()
    try:
        record = image_service.save_image(contents, file.filename, db)
        return record
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("", response_model=list[ImageOut])
def list_images(db: Session = Depends(get_db)):
    return db.query(UploadedImage).order_by(UploadedImage.uploaded_at.desc()).all()


@router.delete("/{image_id}")
def delete_image(image_id: int, db: Session = Depends(get_db)):
    if not image_service.delete_image(image_id, db):
        raise HTTPException(status_code=404, detail="Image not found")
    return {"status": "ok", "message": "Image deleted"}
