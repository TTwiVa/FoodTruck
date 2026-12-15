from contextlib import contextmanager
import sqlite3

from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from app.core.errors import ApiError, conflict


@contextmanager
def transaction(engine, *, write=False):
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
    except OperationalError as exc:
        code = getattr(exc.orig, "sqlite_errorcode", 0) & 0xff
        error = "DB_BUSY" if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) else "DB_UNAVAILABLE"
        raise ApiError(503, error, "잠시 후 다시 시도하세요.") from exc


def versioned(connection, table, conditions, version, **values):
    statement = update(table).where(*conditions, table.c.version == version)
    if connection.execute(statement.values(version=table.c.version + 1, **values)).rowcount != 1:
        raise conflict()


def take_stock(connection, table, session_id, menu_id, quantity, now):
    statement = update(table).where(
        table.c.session_id == session_id, table.c.menu_id == menu_id,
        table.c.remaining_quantity >= quantity, table.c.manual_sold_out.is_(False),
    ).values(remaining_quantity=table.c.remaining_quantity - quantity,
             version=table.c.version + 1, updated_at=now)
    if connection.execute(statement).rowcount != 1:
        raise conflict("OUT_OF_STOCK", "재고가 부족합니다.")
