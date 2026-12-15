from concurrent.futures import ThreadPoolExecutor
import secrets
import sqlite3
from threading import Barrier
from time import monotonic

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event, select, update

from app import main
from app.core import config
from app.db.connection import ROOT, engine_for, ready
from app.db.transaction import transaction
from app.models.tables import admin_sessions, admins
from app.services.auth import set_password

ORIGIN = {"Origin": "http://localhost"}
SCHEMA = {
    "menus", "business_sessions", "menu_inventory", "orders", "order_items",
    "idempotency_keys", "order_events", "inventory_adjustments", "admins",
    "admin_sessions", "shop_settings",
}


@pytest.fixture
def shop(tmp_path, monkeypatch):
    db_path = tmp_path / "orders.db"
    monkeypatch.setattr(main, "database_path", lambda: db_path)
    monkeypatch.setattr(config, "database_path", lambda: db_path)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://localhost")
    monkeypatch.setenv("RATE_LIMIT_ORDER", "100")
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    password = secrets.token_urlsafe(24)
    set_password(engine_for(db_path), password)
    with TestClient(main.app) as client:
        yield client, db_path, password


def login(client, password, headers=ORIGIN):
    result = client.post("/api/admin/login", json={"password": password}, headers=headers)
    assert result.status_code == 200, result.json()
    return result


def call(client, method, path, expected, **kwargs):
    result = client.request(method, "/api" + path, **kwargs)
    assert result.status_code == expected, (path, result.status_code, result.json())
    return result.json()


def admin(client, method, path, expected, body=None, **headers):
    return call(client, method, "/admin" + path, expected, json=body, headers=ORIGIN | headers)


def menu(client, name="Sample", price=1200, active=True):
    return admin(client, "POST", "/menus", 201, dict(
        name=name, unit_label="1개", price=price, active=active,
    ))["id"]


def open_shop(client, stock, expected=201):
    return admin(client, "POST", "/business/open", expected, {
        "inventory": [dict(menu_id=menu_id, quantity=quantity) for menu_id, quantity in stock.items()],
    })


def order(client, key, stock, expected=201, *, walk_in=False):
    body = {"items": [dict(menu_id=menu_id, quantity=quantity) for menu_id, quantity in stock.items()]}
    path = "/admin/orders" if walk_in else "/orders"
    return call(client, "POST", path, expected, json=body, headers=ORIGIN | {"Idempotency-Key": key})


def stock(db_path):
    with sqlite3.connect(db_path) as db:
        return db.execute("SELECT menu_id, remaining_quantity FROM menu_inventory ORDER BY menu_id").fetchall()


def counts(db_path):
    with sqlite3.connect(db_path) as db:
        return tuple(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("orders", "order_items", "order_events", "idempotency_keys"))


def test_t01_menu_and_stock(shop):
    client, db_path, password = shop
    login(client, password)
    empty, sold, hidden = menu(client), menu(client), menu(client, active=False)
    open_shop(client, {empty: 0, sold: 2})
    admin(client, "PATCH", f"/inventory/{sold}", 200, {
        "expected_version": 1, "manual_sold_out": True, "reason": "수동 품절",
    })
    items = call(client, "GET", "/menus", 200)["items"]
    assert [(item["id"], item["sold_out"]) for item in items] == [(empty, True), (sold, True)]
    for key, menu_id in enumerate((empty, sold, hidden)):
        assert order(client, str(key), {menu_id: 1}, 409)["error"]["code"] == "OUT_OF_STOCK"
    admin(client, "PATCH", f"/inventory/{sold}", 409, {
        "expected_version": 1, "delta": 1, "reason": "stale",
    })
    admin(client, "PATCH", f"/inventory/{sold}", 200, {
        "expected_version": 2, "manual_sold_out": False, "delta": 1, "reason": "추가 입고",
    })
    assert stock(db_path) == [(empty, 0), (sold, 3)]
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT delta FROM inventory_adjustments ORDER BY id").fetchall() == [(0,), (1,)]
    admin(client, "PATCH", f"/menus/{sold}", 200, {"expected_version": 1, "active": False})
    admin(client, "PATCH", f"/menus/{sold}", 409, {"expected_version": 1, "price": 2500})
    assert [item["id"] for item in call(client, "GET", "/menus", 200)["items"]] == [empty]


def test_t02_shared_numbering_and_snapshots(shop):
    client, db_path, password = shop
    login(client, password)
    item = menu(client, price=1500)
    open_shop(client, {item: 3})
    mobile = order(client, "same-key", {item: 1})
    admin(client, "PATCH", f"/menus/{item}", 200, {"expected_version": 1, "name": "New", "price": 2000})
    walk = order(client, "same-key", {item: 2}, walk_in=True)
    assert (mobile["order_number"], walk["order_number"]) == (1, 2)
    assert mobile["session_id"] == walk["session_id"]
    assert mobile["public_id"] != walk["public_id"]
    rows = admin(client, "GET", "/orders", 200)["items"]
    assert [(o["source"], o["total_price"], o["items"][0]["menu_name"]) for o in rows] == [
        ("MOBILE", 1500, "Sample"), ("WALK_IN", 4000, "New"),
    ]
    assert stock(db_path) == [(item, 0)]


def simultaneous(client, item, keys):
    barrier = Barrier(len(keys))
    def submit(key):
        barrier.wait(timeout=10)
        return client.post("/api/orders", json={"items": [{"menu_id": item, "quantity": 1}]},
                           headers={"Idempotency-Key": key})
    with ThreadPoolExecutor(max_workers=len(keys)) as pool:
        return list(pool.map(submit, keys))


def test_t03_last_stock_independent_connections(shop):
    client, db_path, password = shop
    login(client, password)
    item = menu(client)
    open_shop(client, {item: 1})
    connections = []
    event.listen(main.app.state.engine, "connect", lambda db, _: connections.append(db))
    results = simultaneous(client, item, ["first", "second"])
    assert sorted(result.status_code for result in results) == [201, 409]
    assert len({id(conn) for conn in connections}) >= 2
    assert stock(db_path) == [(item, 0)]
    assert counts(db_path) == (1, 1, 1, 1)


def test_concurrent_number_sequence(shop):
    client, db_path, password = shop
    login(client, password)
    item = menu(client)
    open_shop(client, {item: 8})
    results = simultaneous(client, item, [f"key-{i}" for i in range(8)])
    assert all(result.status_code == 201 for result in results)
    assert sorted(result.json()["order_number"] for result in results) == list(range(1, 9))
    assert stock(db_path) == [(item, 0)]


def test_t04_full_rollback(shop):
    client, db_path, password = shop
    login(client, password)
    one, two = menu(client), menu(client)
    open_shop(client, {one: 2, two: 0})
    order(client, "try", {one: 1, two: 1}, 409)
    assert stock(db_path) == [(one, 2), (two, 0)]
    assert counts(db_path) == (0, 0, 0, 0)
    assert order(client, "try", {one: 1})["order_number"] == 1


def test_late_database_failure_rolls_back(shop):
    client, db_path, password = shop
    login(client, password)
    item = menu(client)
    open_shop(client, {item: 2})
    with sqlite3.connect(db_path) as db:
        db.execute("""CREATE TRIGGER fail_key BEFORE INSERT ON idempotency_keys
                      BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    with TestClient(main.app, raise_server_exceptions=False) as separate:
        failed = separate.post("/api/orders", json={"items": [{"menu_id": item, "quantity": 1}]},
                               headers={"Idempotency-Key": "late"})
        assert failed.status_code == 500
    assert stock(db_path) == [(item, 2)]
    assert counts(db_path) == (0, 0, 0, 0)
    with sqlite3.connect(db_path) as db:
        db.execute("DROP TRIGGER fail_key")
    assert order(client, "late", {item: 1})["order_number"] == 1


def test_t05_idempotency_after_close_and_concurrent(shop):
    client, db_path, password = shop
    login(client, password)
    item = menu(client)
    open_shop(client, {item: 3})
    results = simultaneous(client, item, ["same", "same"])
    assert [result.status_code for result in results] == [201, 201]
    assert results[0].json() == results[1].json()
    order(client, "same", {item: 2}, 409)
    admin(client, "POST", "/business/close-orders", 200)
    assert order(client, "same", {item: 1}) == results[0].json()
    assert stock(db_path) == [(item, 2)]
    assert counts(db_path) == (1, 1, 1, 1)


def test_t06_versions_and_cancellation(shop):
    client, db_path, password = shop
    login(client, password)
    item = menu(client)
    open_shop(client, {item: 4})
    order(client, "one", {item: 1})
    order(client, "two", {item: 1})
    one, two = (row["id"] for row in admin(client, "GET", "/orders", 200)["items"])
    admin(client, "PATCH", f"/orders/{one}/status", 409, {"status": "COMPLETED", "expected_version": 1})
    cancelled = admin(client, "POST", f"/orders/{one}/cancel", 200, {"reason": "취소", "expected_version": 1})
    assert cancelled["payment_status"] == "VOID"
    admin(client, "POST", f"/orders/{one}/cancel", 409, {"reason": "중복", "expected_version": 2})
    admin(client, "PATCH", f"/orders/{two}/status", 200, {"status": "COOKING", "expected_version": 1})
    admin(client, "PATCH", f"/orders/{two}/status", 409, {"status": "COMPLETED", "expected_version": 1})
    replay = admin(client, "PATCH", f"/orders/{two}/status", 200, {"status": "COOKING", "expected_version": 2})
    assert replay["version"] == 2
    admin(client, "PATCH", f"/orders/{two}/status", 409, {"status": "RECEIVED", "expected_version": 2})
    admin(client, "PATCH", f"/orders/{two}/status", 200, {"status": "COMPLETED", "expected_version": 2})
    admin(client, "POST", f"/orders/{two}/cancel", 200, {"reason": "조리 후 취소", "expected_version": 3})
    assert stock(db_path) == [(item, 3)]
    assert counts(db_path) == (2, 2, 6, 2)


def test_t07_business_and_close_guards(shop):
    client, _, password = shop
    login(client, password)
    item = menu(client)
    session = open_shop(client, {item: 3})
    assert session["business_date"]
    open_shop(client, {item: 3}, 409)
    admin(client, "PATCH", "/business/mobile", 200, {"mobile_enabled": False})
    order(client, "paused", {item: 1}, 409)
    order(client, "walk", {item: 1}, walk_in=True)
    admin(client, "PATCH", "/business/mobile", 200, {"mobile_enabled": True})
    order(client, "resumed", {item: 1})
    first, second = (row["id"] for row in admin(client, "GET", "/orders", 200)["items"])
    admin(client, "PATCH", f"/orders/{first}/status", 200, {"status": "COOKING", "expected_version": 1})
    admin(client, "POST", "/business/close-orders", 200)
    order(client, "new", {item: 1}, 409)
    order(client, "new", {item: 1}, 409, walk_in=True)
    admin(client, "POST", "/business/close", 409, {"confirm_unpaid": True})
    admin(client, "PATCH", f"/orders/{first}/status", 200, {"status": "COMPLETED", "expected_version": 2})
    admin(client, "POST", f"/orders/{second}/cancel", 200, {"reason": "마감", "expected_version": 1})
    assert admin(client, "POST", "/business/close", 409)["error"]["code"] == "UNPAID_ORDERS"
    admin(client, "POST", "/business/close", 200, {"confirm_unpaid": True})
    next_session = open_shop(client, {item: 1})
    assert next_session["session_id"] != session["session_id"]
    assert order(client, "next", {item: 1})["order_number"] == 1


def test_busy_bounded_wait(shop):
    client, db_path, password = shop
    login(client, password)
    item = menu(client)
    open_shop(client, {item: 1})
    with sqlite3.connect(db_path) as blocker:
        blocker.execute("BEGIN IMMEDIATE")
        start = monotonic()
        assert order(client, "blocked", {item: 1}, 503)["error"]["code"] == "DB_BUSY"
        assert 4.8 <= monotonic() - start < 8
    assert stock(db_path) == [(item, 1)]
    assert counts(db_path) == (0, 0, 0, 0)


def test_auth_origin_expiry_logout_and_reset(shop, monkeypatch):
    client, db_path, password = shop
    call(client, "GET", "/admin/menus", 401)
    admin(client, "POST", "/menus", 401, {"name": "A", "unit_label": "1개", "price": 1})
    call(client, "POST", "/admin/login", 403, json={"password": password},
         headers={"Origin": "https://other.invalid"})
    result = login(client, password, {"Referer": "http://localhost/admin/login"})
    assert "HttpOnly" in result.headers["set-cookie"] and "SameSite=lax" in result.headers["set-cookie"]
    call(client, "POST", "/admin/menus", 403, json={"name": "A", "unit_label": "1개", "price": 1})
    cookie = dict(client.cookies)
    admin(client, "POST", "/logout", 200)
    call(client, "GET", "/admin/me", 401, headers={"Cookie": f"foodtruck_admin={cookie['foodtruck_admin']}"})
    login(client, password)
    engine = engine_for(db_path)
    with transaction(engine, write=True) as db:
        assert db.scalar(select(admins.c.password_hash)).startswith("$argon2id$")
        db.execute(update(admin_sessions).values(expires_at="2000-01-01T00:00:00+00:00"))
    call(client, "GET", "/admin/me", 401)
    login(client, password)
    key = secrets.token_hex(32)
    monkeypatch.setenv("APP_SECRET", key)
    call(client, "GET", "/admin/me", 401)
    login(client, password)
    set_password(engine, secrets.token_urlsafe(24), reset=True)
    call(client, "GET", "/admin/me", 401)
    call(client, "POST", "/admin/login", 401, json={"password": password}, headers=ORIGIN)


def test_login_limit_and_invalid_orders(shop, monkeypatch):
    client, _, password = shop
    monkeypatch.setenv("RATE_LIMIT_LOGIN", "2")
    for _ in range(2):
        call(client, "POST", "/admin/login", 401, json={"password": "invalid"}, headers=ORIGIN)
    call(client, "POST", "/admin/login", 429, json={"password": password}, headers=ORIGIN)
    item = {"menu_id": 1, "quantity": 1}
    for body in ({"items": [item, item]}, {"items": [dict(item, quantity=True)]},
                 {"items": [dict(item, price=1)]}):
        call(client, "POST", "/orders", 422, json=body, headers={"Idempotency-Key": "x"})
    call(client, "POST", "/orders", 422, json={"items": [item]})
    call(client, "POST", "/orders", 413, content=" " * (32 * 1024 + 1))


@pytest.mark.parametrize("baseline", [False, True])
def test_migrations_and_constraints(tmp_path, monkeypatch, baseline):
    path = tmp_path / "orders.db"
    monkeypatch.setattr(config, "database_path", lambda: path)
    alembic = Config(str(ROOT / "alembic.ini"))
    if baseline:
        command.upgrade(alembic, "0001")
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE migration_probe (value TEXT)")
            db.execute("INSERT INTO migration_probe VALUES ('preserved')")
    command.upgrade(alembic, "head")
    engine = engine_for(path)
    assert ready(engine)
    with sqlite3.connect(path) as db:
        assert SCHEMA <= {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
        if baseline:
            assert db.execute("SELECT value FROM migration_probe").fetchone() == ("preserved",)
        db.execute("PRAGMA foreign_keys=ON")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO menu_inventory VALUES (99, 99, 0, 0, 0, 1, 'now')")
        db.execute("INSERT INTO business_sessions (business_date,status,opened_at) VALUES ('2026-12-15','OPEN','now')")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO business_sessions (business_date,status,opened_at) VALUES ('2026-12-15','CLOSING','now')")

def test_production_secure_cookie(shop, monkeypatch):
    _, _, password = shop
    origin = "https://orders.example.org"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PUBLIC_HOST", "orders.example.org")
    monkeypatch.setenv("PUBLIC_BASE_URL", origin)
    with TestClient(main.app, base_url=origin) as client:
        result = login(client, password, {"Origin": origin})
        assert "Secure" in result.headers["set-cookie"]
        call(client, "GET", "/admin/me", 200)



def test_t08_customer_scope(shop, monkeypatch):
    client, db_path, password = shop
    login(client, password)
    item = menu(client, price=1730)
    session = open_shop(client, {item: 3})
    receipt = order(client, "customer", {item: 2})
    path = "/api/orders/" + receipt["public_id"]
    query = {"session_id": session["session_id"], "order_number": receipt["order_number"]}

    sessions = call(client, "GET", "/business/sessions", 200)["items"]
    assert sessions == [{key: session[key] for key in ("session_id", "business_date", "status")}]
    with TestClient(main.app) as guest:
        assert call(guest, "POST", "/orders/lookup", 200, json=query) == {
            "order_number": 1, "status": "RECEIVED",
        }
        detail = guest.get(path)
        assert detail.status_code == 200
        assert detail.headers["cache-control"] == "no-store"
        assert detail.json() == {
            "order_number": 1, "status": "RECEIVED", "payment_status": "UNPAID",
            "total_price": 3460, "version": 1, "payment_instructions": None,
            "items": [{"menu_name": "Sample", "unit_label": "1개", "unit_price": 1730, "quantity": 2}],
        }
        random_id = secrets.token_urlsafe(24)
        absent = guest.get("/api/orders/" + random_id)
        assert absent.status_code == 404 and random_id not in absent.text
        assert absent.headers["cache-control"] == "no-store"
        call(guest, "POST", "/orders/lookup", 404, json={**query, "order_number": 2})
        assert guest.patch(path, json={"status": "COMPLETED"}).status_code == 405
        assert guest.post(path + "/payment").status_code == 404
        call(guest, "PATCH", "/admin/orders/1/status", 401,
             headers=ORIGIN, json={"status": "COOKING", "expected_version": 1})

    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO shop_settings (id,bank_name,bank_account,account_holder) VALUES (1,?,?,?)",
                   ("fixture bank", "fixture account", "fixture holder"))
    assert client.get(path).json()["payment_instructions"] is None
    first = admin(client, "GET", "/orders", 200)["items"][0]
    admin(client, "PATCH", f"/orders/{first['id']}/status", 200,
          {"status": "COOKING", "expected_version": 1})
    admin(client, "PATCH", f"/orders/{first['id']}/status", 200,
          {"status": "COMPLETED", "expected_version": 2})
    assert client.get(path).json()["payment_instructions"]["bank_name"] == "fixture bank"

    monkeypatch.setenv("RATE_LIMIT_LOOKUP", "1")
    monkeypatch.setenv("RATE_LIMIT_READ", "1")
    with TestClient(main.app) as guest:
        call(guest, "POST", "/orders/lookup", 200, json=query)
        call(guest, "POST", "/orders/lookup", 429, json=query)
        assert guest.get(path).status_code == 200
        assert guest.get(path).status_code == 429


def test_recent_sessions_prefers_active_and_caps_results(shop):
    client, db_path, _ = shop
    with sqlite3.connect(db_path) as db:
        for i in range(12):
            db.execute("INSERT INTO business_sessions (business_date,status,opened_at) VALUES (?,?,?)",
                       ("2026-12-15", "OPEN" if i == 0 else "CLOSED", "2026-12-15T12:00:00+00:00"))
    sessions = call(client, "GET", "/business/sessions", 200)["items"]
    assert len(sessions) == 10
    assert [row["session_id"] for row in sessions[:3]] == [1, 12, 11]
    assert all(set(row) == {"session_id", "business_date", "status"} for row in sessions)
