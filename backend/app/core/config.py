import os
from pathlib import Path

from pydantic import AnyHttpUrl, ValidationError


def database_path() -> Path:
    if os.environ.get("DATABASE_PATH") != "/data/orders.db":
        raise RuntimeError("DATABASE_PATH must match the /data mount")
    return Path("/data/orders.db")


def production() -> bool:
    env = os.getenv("APP_ENV")
    if env not in {"development", "production"}:
        raise RuntimeError("Invalid APP_ENV")
    if env == "development":
        return False
    origin = os.getenv("PUBLIC_BASE_URL", "")
    host = os.getenv("PUBLIC_HOST", "")
    secret = os.getenv("APP_SECRET", "").strip()
    try:
        url = AnyHttpUrl(origin)
    except ValidationError:
        raise RuntimeError("Invalid production origin") from None
    if (url.scheme != "https" or not url.host or url.host != host
            or origin != f"https://{host}" or len(secret.encode()) < 32):
        raise RuntimeError("Check production HTTPS origin and APP_SECRET")
    return True
