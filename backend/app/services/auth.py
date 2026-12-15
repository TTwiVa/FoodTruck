from datetime import UTC, datetime, timedelta
from hmac import digest
import os
from secrets import token_urlsafe
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import delete, insert, select, update

from app.core.errors import ApiError, conflict, invalid, missing
from app.db.transaction import transaction
from app.models.tables import admin_sessions, admins

COOKIE = "foodtruck_admin"
SESSION_SECONDS = 12 * 60 * 60
password_hasher = PasswordHasher(parallelism=1)
password_checks = BoundedSemaphore(2)


def unauthenticated():
    return ApiError(401, "UNAUTHENTICATED", "관리자 로그인이 필요합니다.")


def utc_now():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def token_hash(token):
    return digest(os.environ["APP_SECRET"].encode(), token.encode(), "sha256").hex()


def authenticate(db, token):
    if not token or len(token) != 43 or not token.isascii():
        raise unauthenticated()
    row = db.execute(select(admin_sessions).where(
        admin_sessions.c.token_hash == token_hash(token),
        admin_sessions.c.revoked_at.is_(None),
        admin_sessions.c.expires_at > utc_now(),
    )).mappings().one_or_none()
    if row is None:
        raise unauthenticated()
    return row


def issue_session(engine, password, old_token=None):
    with transaction(engine) as db:
        encoded = db.scalar(select(admins.c.password_hash).where(admins.c.id == 1))
    if encoded is None:
        raise unauthenticated()
    if not password_checks.acquire(blocking=False):
        raise ApiError(503, "LOGIN_BUSY", "잠시 후 다시 시도하세요.")
    try:
        password_hasher.verify(encoded, password)
    except VerificationError:
        raise unauthenticated() from None
    finally:
        password_checks.release()

    token = token_urlsafe(32)
    now = utc_now()
    expires = (datetime.fromisoformat(now) + timedelta(seconds=SESSION_SECONDS)).isoformat(
        timespec="microseconds"
    )
    with transaction(engine, write=True) as db:
        if db.scalar(select(admins.c.password_hash).where(admins.c.id == 1)) != encoded:
            raise unauthenticated()
        db.execute(delete(admin_sessions).where(admin_sessions.c.expires_at <= now))
        if old_token and len(old_token) == 43 and old_token.isascii():
            db.execute(update(admin_sessions).where(admin_sessions.c.token_hash == token_hash(old_token),
                                                    admin_sessions.c.revoked_at.is_(None))
                       .values(revoked_at=now))
        db.execute(insert(admin_sessions).values(admin_id=1, token_hash=token_hash(token),
                                                 created_at=now, expires_at=expires))
    return token


def set_password(engine, password, *, reset=False):
    if not 12 <= len(password) <= 256 or not password.strip():
        raise invalid("비밀번호는 12~256자여야 합니다.")
    encoded = password_hasher.hash(password)
    now = utc_now()
    with transaction(engine, write=True) as db:
        exists = db.scalar(select(admins.c.id).where(admins.c.id == 1)) is not None
        if reset:
            if not exists:
                raise missing()
            db.execute(update(admins).where(admins.c.id == 1).values(password_hash=encoded))
            db.execute(update(admin_sessions).where(admin_sessions.c.revoked_at.is_(None))
                       .values(revoked_at=now))
        else:
            if exists:
                raise conflict("ADMIN_EXISTS", "이미 관리자가 등록되어 있습니다.")
            db.execute(insert(admins).values(id=1, password_hash=encoded, created_at=now))
