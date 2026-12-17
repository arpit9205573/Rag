import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

ROOT_DIR = Path(__file__).resolve().parents[3]
load_dotenv(ROOT_DIR / ".env")


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def database_url() -> str:
    url = make_url(required("DATABASE_URL"))
    if url.drivername.split("+", 1)[0] in {"postgres", "postgresql"}:
        query = dict(url.query)
        query.pop("sslmode", None)
        query.pop("channel_binding", None)
        return url.set(
            drivername="postgresql+pg8000", query=query
        ).render_as_string(hide_password=False)
    return url.render_as_string(hide_password=False)


def cors_origins() -> list[str]:
    return [origin.strip() for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",") if origin.strip()]


STORAGE_DIR = Path(os.getenv("STORAGE_DIR", str(ROOT_DIR / "storage"))).resolve()
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
ACCESS_TOKEN_MINUTES = 60 * 24
CHUNK_CHARACTERS = 3600
CHUNK_OVERLAP = 400
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".txt", ".md"}
