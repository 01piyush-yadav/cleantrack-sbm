import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _database_uri() -> str:
    uri = os.environ.get("DATABASE_URL")
    if not uri:
        return f"sqlite:///{os.path.join(BASE_DIR, 'cleantrack.db')}"
    # Render/Heroku sometimes provide postgres://, which SQLAlchemy 2.0 rejects
    if uri.startswith("postgres://"):
        uri = uri.replace("postgres://", "postgresql://", 1)
    return uri


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "cleantrack-sbm-dev-secret-key-change-in-prod")
    # Easily switch to PostgreSQL by setting DATABASE_URL, e.g.:
    # postgresql://user:password@localhost:5432/cleantrack
    SQLALCHEMY_DATABASE_URI = _database_uri()
    AUTO_SEED = os.environ.get("AUTO_SEED", "0") == "1"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB limit
    ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png"}
    MODEL_PATH = os.path.join(BASE_DIR, "ai", "cleantrack_model.keras")
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = None
