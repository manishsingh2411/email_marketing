import uuid
from pathlib import Path

from PIL import Image
from sqlalchemy.orm import Session

from app.config import UPLOAD_DIR
from app.models import UploadedImage

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_SIZE_MB = 5


def save_image(file_bytes: bytes, original_name: str, db: Session) -> UploadedImage:
    ext = original_name.lower().rsplit(".", 1)[-1] if "." in original_name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported image type: .{ext}. Allowed: {', '.join(ALLOWED_EXTENSIONS)}")

    if len(file_bytes) > MAX_SIZE_MB * 1024 * 1024:
        raise ValueError(f"File too large. Maximum size is {MAX_SIZE_MB}MB")

    stored_name = f"{uuid.uuid4().hex}.{ext}"
    file_path = UPLOAD_DIR / stored_name

    with open(file_path, "wb") as f:
        f.write(file_bytes)

    try:
        img = Image.open(file_path)
        img.verify()
    except Exception:
        file_path.unlink(missing_ok=True)
        raise ValueError("Invalid image file — could not be opened")

    url = f"/static/uploads/{stored_name}"

    record = UploadedImage(
        original_name=original_name,
        stored_name=stored_name,
        url=url,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def delete_image(image_id: int, db: Session) -> bool:
    record = db.query(UploadedImage).filter(UploadedImage.id == image_id).first()
    if not record:
        return False

    file_path = UPLOAD_DIR / record.stored_name
    file_path.unlink(missing_ok=True)

    db.delete(record)
    db.commit()
    return True
