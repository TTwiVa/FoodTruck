import secrets
import sqlite3

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import main
from app.core import config
from app.db.connection import HEAD, ROOT, engine_for


@pytest.fixture
def path(tmp_path, monkeypatch):
    db = tmp_path / "orders.db"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(main, "database_path", lambda: db)
    monkeypatch.setattr(config, "database_path", lambda: db)
    return db


@pytest.fixture
def migrated(path):
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    return path


def test_missing_database(path):
    with TestClient(main.app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/ready").status_code == 503
        assert not path.exists()


def test_new_connections(migrated):
    engine = engine_for(migrated)
    for _ in range(2):
        with engine.connect() as conn:
            for name, expected in (("journal_mode", "wal"), ("foreign_keys", 1),
                                   ("busy_timeout", 5000), ("synchronous", 2)):
                assert conn.exec_driver_sql(f"PRAGMA {name}").scalar_one() == expected
            assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == HEAD


def test_revision_change(migrated):
    with TestClient(main.app) as client:
        assert client.get("/api/ready").status_code == 200
        with sqlite3.connect(migrated) as db:
            db.execute("UPDATE alembic_version SET version_num='old'")
        assert client.get("/api/ready").status_code == 503
        assert client.get("/api/health").status_code == 200


@pytest.fixture
def production(monkeypatch, migrated):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PUBLIC_HOST", "orders.example.org")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://orders.example.org")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))


@pytest.mark.parametrize("key,value", [
    ("PUBLIC_BASE_URL", "http://orders.example.org"),
    ("PUBLIC_BASE_URL", "https://"),
    ("APP_SECRET", "short"),
    ("APP_SECRET", ""),
])
def test_invalid_config(production, migrated, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError, match="production"):
        with TestClient(main.app):
            pytest.fail("invalid settings accepted")


def test_mount_path(monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", "/tmp/orders.db")
    with pytest.raises(RuntimeError, match="DATABASE_PATH"):
        with TestClient(main.app):
            pytest.fail("wrong mount accepted")


@pytest.mark.parametrize("fault", ["missing", "directory", "revision", "corrupt"])
def test_production_rejects_database(production, migrated, fault):
    if fault == "revision":
        with sqlite3.connect(migrated) as db:
            db.execute("UPDATE alembic_version SET version_num='old'")
    else:
        migrated.unlink()
        if fault == "directory":
            migrated.mkdir()
        if fault == "corrupt":
            migrated.write_bytes(b"invalid database")
    with pytest.raises(RuntimeError, match="Database unavailable"):
        with TestClient(main.app):
            pytest.fail("invalid database accepted")
    if fault == "missing":
        assert not migrated.exists()


def test_valid_production(production, migrated):
    with TestClient(main.app) as client:
        assert client.get("/api/ready").status_code == 200
