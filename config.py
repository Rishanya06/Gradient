import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def is_production():
    environment = os.getenv(
        "GRADIENT_ENV",
        os.getenv("FLASK_ENV", "development")
    )
    return environment.lower() == "production"


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")

    if not SECRET_KEY:
        if is_production():
            raise RuntimeError(
                "SECRET_KEY must be configured in production."
            )
        SECRET_KEY = "dev-only-change-this-secret"

    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{BASE_DIR / 'instance' / 'gradient.db'}"
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = is_production()

    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = is_production()

    MAX_CONTENT_LENGTH = 6 * 1024 * 1024

    PRIVATE_UPLOAD_FOLDER = os.getenv(
        "PRIVATE_UPLOAD_FOLDER",
        str(BASE_DIR / "instance" / "private_uploads")
    )

    # This application currently stores SQLite data and uploaded resumes
    # on its local filesystem. Render Free does not preserve those files.
    ALLOW_EPHEMERAL_STORAGE = (
        os.getenv("ALLOW_EPHEMERAL_STORAGE", "0") == "1"
    )

    if is_production() and not ALLOW_EPHEMERAL_STORAGE:
        raise RuntimeError(
            "GRADIENT currently uses local database and resume storage. "
            "On ephemeral hosting, this data can disappear. "
            "For a disposable demonstration only, explicitly set "
            "ALLOW_EPHEMERAL_STORAGE=1. For real deployment, implement "
            "persistent database and file storage first."
        )
