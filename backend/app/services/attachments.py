"""Secure image upload and retrieval for the multimodal assistant.

Every image is decoded and re-encoded with Pillow: this verifies it really is an image (whatever the file name or
declared type says), strips EXIF/GPS metadata, flattens animations to the first frame and bounds its size so it fits the
LLM vision limits. Files live outside the web root and are only served to their owner (or staff) through the API.
"""
from __future__ import annotations

import base64
import hashlib
import io
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ChatAttachment, Customer
from app.services.common import ServiceError, audit

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard


def _root() -> Path:
    p = Path(get_settings().upload_dir).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def save_image(db: Session, customer: Customer, filename: str, data: bytes) -> ChatAttachment:
    s = get_settings()
    if not data:
        raise ServiceError("empty_file", "The file is empty.")
    if len(data) > s.max_image_mb * 1024 * 1024:
        raise ServiceError("file_too_large", f"Images must be smaller than {s.max_image_mb:g} MB.", status=413)
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise ServiceError("unsupported_image", "Upload a JPEG, PNG, WEBP or GIF image.", status=415)
        img = Image.open(io.BytesIO(data))
        img.seek(0)
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            img = bg
        elif img.mode == "L":
            img = img.convert("RGB")
        img.thumbnail((s.image_max_side, s.image_max_side), Image.LANCZOS)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as e:
        if isinstance(e, Image.DecompressionBombError):
            raise ServiceError("image_too_large", "That image's dimensions are too large.", status=413)
        raise ServiceError("invalid_image", "That file isn't a readable image.", status=415)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=86, optimize=True)  # re-encode; no metadata is carried over
    clean = out.getvalue()
    digest = hashlib.sha256(clean).hexdigest()
    folder = _root() / str(customer.id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.jpg"
    path.write_bytes(clean)
    att = ChatAttachment(customer_id=customer.id, original_filename=(filename or "image")[:200], media_type="image/jpeg",
                         storage_path=str(path.relative_to(_root())), size_bytes=len(clean), width=img.width, height=img.height,
                         sha256=digest)
    db.add(att)
    db.flush()
    audit(db, "attachment.uploaded", actor_user_id=customer.user_id, actor_type="customer", entity_type="attachment",
          entity_id=att.id, details={"bytes": len(clean), "w": img.width, "h": img.height})
    return att


def owned(db: Session, customer_id: int, ids: list[int]) -> list[ChatAttachment]:
    ids = list(dict.fromkeys(int(i) for i in ids or []))
    if not ids:
        return []
    if len(ids) > get_settings().max_images_per_message:
        raise ServiceError("too_many_images", f"Attach at most {get_settings().max_images_per_message} images per message.")
    rows = {a.id: a for a in db.scalars(select(ChatAttachment).where(ChatAttachment.id.in_(ids)))}
    # same error for "missing" and "someone else's": no information leak
    if any(i not in rows or rows[i].customer_id != customer_id for i in ids):
        raise ServiceError("attachment_not_found", "One or more images were not found on your account.", status=404)
    return [rows[i] for i in ids]


def read_bytes(att: ChatAttachment) -> bytes:
    path = (_root() / att.storage_path).resolve()
    if _root() not in path.parents:
        raise ServiceError("attachment_not_found", "Image not found.", status=404)
    return path.read_bytes()


def as_llm_part(att: ChatAttachment) -> dict:
    return {"type": "image", "media_type": att.media_type, "data": base64.b64encode(read_bytes(att)).decode(), "attachment_id": att.id}


def public_meta(att: ChatAttachment) -> dict:
    return {"attachment_id": att.id, "url": f"/api/chat/attachments/{att.id}", "width": att.width, "height": att.height,
            "filename": att.original_filename}
