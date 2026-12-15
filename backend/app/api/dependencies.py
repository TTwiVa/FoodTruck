from collections import OrderedDict
from contextlib import contextmanager
import os
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from fastapi import Request

from app.core.errors import ApiError
from app.db.connection import ready
from app.db.transaction import transaction
from app.services.auth import COOKIE, authenticate


def same_origin(request):
    expected = os.environ.get("PUBLIC_BASE_URL")
    origin = request.headers.get("origin")
    if origin is None:
        try:
            reference = urlsplit(request.headers.get("referer", ""))
            if reference.netloc:
                origin = f"{reference.scheme}://{reference.netloc}"
        except ValueError:
            pass
    if not expected or origin != expected:
        raise ApiError(403, "INVALID_ORIGIN", "요청 출처를 확인할 수 없습니다.")


def engine(request):
    db = request.app.state.engine
    if not ready(db):
        raise ApiError(503, "DB_UNAVAILABLE", "데이터베이스를 확인하세요.")
    return db


def public_db(request: Request):
    with transaction(engine(request)) as db:
        yield db


@contextmanager
def request_db(request: Request, *, write=False):
    with transaction(engine(request), write=write) as db:
        yield db
        changes = db.info.pop("changed", ())
    if changes:
        request.app.state.events.publish(changes)


def admin_db(request: Request):
    write = request.method != "GET"
    if write:
        same_origin(request)
    with request_db(request, write=write) as db:
        session = authenticate(db, request.cookies.get(COOKIE))
        db.info["admin_id"] = session["admin_id"]
        yield db


class RateLimits:
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = Lock()

    def allow(self, group, client, limit):
        now = monotonic()
        key = (group, client)
        with self.lock:
            tokens, last = self.entries.pop(key, (limit, now))
            tokens = min(limit, tokens + (now - last) * limit / 60)
            allowed = tokens >= 1
            self.entries[key] = (tokens - int(allowed), now)
            if len(self.entries) > 4096:
                self.entries.popitem(last=False)
        return allowed


def throttle(request, group, default):
    limit = max(1, int(os.environ.get(f"RATE_LIMIT_{group}", str(default))))
    client = request.client.host if request.client else "unknown"
    if not request.app.state.rates.allow(group, client, limit):
        raise ApiError(429, "RATE_LIMITED", "잠시 후 다시 시도하세요.")
