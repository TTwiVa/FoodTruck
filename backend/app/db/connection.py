from pathlib import Path
import sqlite3

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
HEAD = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_current_head()


def engine_for(path: Path, *, migrate: bool = False):
    def connect():
        # Only an explicit migration may create a missing file.
        mode = "rwc" if migrate else "rw"
        db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, check_same_thread=False, autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL)
        try:
            db.execute("PRAGMA busy_timeout=5000")
            pragma = "PRAGMA journal_mode=WAL" if migrate else "PRAGMA journal_mode"
            if db.execute(pragma).fetchone()[0] != "wal":
                raise sqlite3.OperationalError("WAL required")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            return db
        except Exception:
            db.close()
            raise

    return create_engine("sqlite://", creator=connect, poolclass=NullPool, hide_parameters=True)


def ready(engine) -> bool:
    try:
        with engine.connect() as conn:
            rows = conn.exec_driver_sql("SELECT version_num FROM alembic_version").all()
            return HEAD is not None and rows == [(HEAD,)]
    except (SQLAlchemyError, sqlite3.Error, OSError):
        return False
