from functools import wraps
import os
import uuid
from flask import abort, current_app, jsonify, request
from flask_login import current_user
from PIL import Image
from werkzeug.utils import secure_filename

from models import Notification, db

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def is_api_request() -> bool:
    return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"


def role_required(*roles):
    """Decorator enforcing Flask-Login authentication and one of the allowed roles."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                if is_api_request():
                    return jsonify({"error": "Authentication required"}), 401
                abort(401)
            if current_user.role not in roles:
                if is_api_request():
                    return jsonify({"error": "Forbidden: insufficient role permissions"}), 403
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_validated_image(file_storage, prefix: str = "report") -> tuple[str | None, str | None]:
    """
    Validate JPG/PNG file (extension, size <= 5MB, valid Pillow image),
    save with secure UUID filename under UPLOAD_FOLDER, and return (web_path, abs_path).
    Raises ValueError on validation failure.
    """
    if not file_storage or not file_storage.filename:
        raise ValueError("No image file provided.")

    if not allowed_file(file_storage.filename):
        raise ValueError("Invalid file type. Only JPG and PNG images are allowed.")

    # Check actual stream size
    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    if size == 0:
        raise ValueError("Uploaded image file is empty.")
    if size > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds maximum allowed size of 5 MB.")

    # Verify image integrity via Pillow
    try:
        with Image.open(file_storage.stream) as img:
            img.verify()
            fmt = (img.format or "").upper()
            if fmt not in {"JPEG", "PNG"}:
                raise ValueError("Uploaded file is not a valid JPEG or PNG image.")
    except ValueError:
        raise
    except Exception:
        raise ValueError("Corrupted or invalid image file.")

    file_storage.stream.seek(0)
    safe_name = secure_filename(file_storage.filename)
    ext = safe_name.rsplit(".", 1)[1].lower() if "." in safe_name else "jpg"
    stem = safe_name.rsplit(".", 1)[0][:40] if "." in safe_name else "upload"
    unique_name = f"{prefix}_{uuid.uuid4().hex[:12]}_{stem}.{ext}"

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    abs_path = os.path.join(upload_dir, unique_name)
    file_storage.save(abs_path)

    web_path = f"/static/uploads/{unique_name}"
    return web_path, abs_path


def create_notification(user_id: int, message: str):
    notif = Notification(user_id=user_id, message=message[:500])
    db.session.add(notif)
    return notif
