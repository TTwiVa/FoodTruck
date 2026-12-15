import asyncio
from concurrent.futures import ThreadPoolExecutor
import csv
from io import StringIO
import sqlite3
from threading import Barrier

from fastapi.testclient import TestClient

from app import main
from app.services.events import EventHub
from test_ordering import ORIGIN, admin, call, login, menu, open_shop, order, shop


def prepare(shop, prices, quantities=None):
    client, _, password = shop
    login(client, password)
    menus = [menu(client, name="=검증,꼬치" if i == 0 else f"검증 {i}", price=price)
             for i, price in enumerate(prices)]
    session = open_shop(client, {item: 6 for item in menus})
    receipts = [order(client, f"first-{i}", {item: (quantities or {}).get(i, 1)})
                for i, item in enumerate(menus)]
    rows = admin(client, "GET", "/orders", 200)["items"]
    return client, menus, session, rows, receipts


def status(client, row, state, version):
    return admin(client, "PATCH", f"/orders/{row['id']}/status", 200,
                 {"status": state, "expected_version": version})


def complete(client, row):
    status(client, row, "COOKING", 1)
    status(client, row, "COMPLETED", 2)


def pay(client, row, method="CARD", version=3, expected=200):
    return admin(client, "POST", f"/orders/{row['id']}/payment", expected,
                 {"method": method, "expected_version": version})


def test_t10_payment_guards_and_records(shop):
    client, _, session, rows, receipts = prepare(shop, [1400, 2600, 4900, 1200])
    first, second, cancelled, unpaid = rows
    pay(client, first, version=1, expected=409)
    status(client, first, "COOKING", 1)
    pay(client, first, version=2, expected=409)
    status(client, first, "COMPLETED", 2)
    pay(client, first, version=2, expected=409)
    call(client, "POST", f"/admin/orders/{first['id']}/payment", 403,
         headers={"Origin": "https://invalid.example"}, json={"method": "CARD", "expected_version": 3})
    with TestClient(main.app) as guest:
        call(guest, "POST", f"/admin/orders/{first['id']}/payment", 401, headers=ORIGIN,
             json={"method": "CARD", "expected_version": 3})
    call(client, "POST", f"/admin/orders/{first['id']}/payment", 422, headers=ORIGIN,
         json={"method": "CARD", "expected_version": 3, "total_price": 1})
    paid = pay(client, first)
    assert paid["payment_status"] == "PAID" and paid["payment_method"] == "CARD"
    assert paid["total_price"] == 1400 and paid["paid_by"] == 1 and paid["version"] == 4
    assert paid["paid_at"].endswith("+00:00")
    pay(client, first, version=4, expected=409)
    complete(client, second)
    assert pay(client, second, "BANK_TRANSFER")["total_price"] == 2600
    admin(client, "POST", f"/orders/{cancelled['id']}/cancel", 200,
          {"reason": "검증", "expected_version": 1})
    pay(client, cancelled, version=2, expected=409)
    complete(client, unpaid)
    admin(client, "POST", "/business/close-orders", 200)
    review = admin(client, "GET", "/business/close-review", 200)
    assert review["session_id"] == session["session_id"]
    assert review["unpaid_total"] == 1200 and len(review["unpaid"]) == 1
    admin(client, "POST", "/business/close", 409)
    admin(client, "POST", "/business/close", 409,
          {"confirm_unpaid": True, "confirmed_unpaid_ids": []})
    admin(client, "POST", "/business/close", 200,
          {"confirm_unpaid": True, "confirmed_unpaid_ids": [unpaid["id"]]})
    pay(client, unpaid, expected=409)
    detail = call(client, "GET", "/orders/" + receipts[0]["public_id"], 200)
    assert detail["payment_status"] == "PAID" and detail["payment_instructions"] is None

    with sqlite3.connect(shop[1]) as db:
        assert db.execute("""SELECT payment_method,total_price,paid_at,paid_by
                             FROM orders WHERE id=?""", (first["id"],)).fetchone() == (
            "CARD", 1400, paid["paid_at"], 1,
        )
        assert db.execute("""SELECT before_state,after_state FROM order_events
                             WHERE action='PAYMENT_RECORDED' ORDER BY id""").fetchall() == [
            ("UNPAID", "PAID"), ("UNPAID", "PAID"),
        ]


def test_t10_concurrency_and_audit_failure(shop):
    client, _, _, rows, _ = prepare(shop, [8800, 1800])
    first, second = rows
    complete(client, first)
    complete(client, second)
    barrier = Barrier(2)

    def payment(method):
        barrier.wait(timeout=5)
        return client.post(f"/api/admin/orders/{first['id']}/payment", headers=ORIGIN,
                           json={"method": method, "expected_version": 3}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(payment, ["CARD", "BANK_TRANSFER"])) == [200, 409]

    with sqlite3.connect(shop[1]) as db:
        db.execute("""CREATE TRIGGER fail_payment_event BEFORE INSERT ON order_events
                      WHEN NEW.action = 'PAYMENT_RECORDED'
                      BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
    with TestClient(main.app, raise_server_exceptions=False) as separate:
        login(separate, shop[2])
        seen = []
        separate.app.state.events.publish = lambda kinds: seen.append(set(kinds))
        response = separate.post(f"/api/admin/orders/{second['id']}/payment", headers=ORIGIN,
                                 json={"method": "CARD", "expected_version": 3})
        assert response.status_code == 500
        assert seen == []
    with sqlite3.connect(shop[1]) as db:
        assert db.execute("SELECT payment_status,payment_method,version FROM orders WHERE id=?",
                          (second["id"],)).fetchone() == ("UNPAID", None, 3)
        assert db.execute("SELECT count(*) FROM order_events WHERE action='PAYMENT_RECORDED'").fetchone() == (1,)


def test_history_csv_and_settings(shop):
    client, menus, first_session, rows, receipts = prepare(shop, [1300, 2100, 2500, 900], {0: 2})
    account = {"bank_name": "테스트은행", "bank_account": "000-000", "account_holder": "검증용"}
    admin(client, "PATCH", "/settings", 422, {"bank_name": account["bank_name"]})
    admin(client, "PATCH", "/settings", 422, {"mobile_max_quantity": 0})
    admin(client, "PATCH", "/settings", 200, {**account, "mobile_max_quantity": 1})
    assert admin(client, "GET", "/settings", 200) == {**account, "mobile_max_quantity": 1}
    call(client, "POST", "/orders", 422,
         headers={"Idempotency-Key": "limit"}, json={"items": [{"menu_id": menus[0], "quantity": 2}]})
    assert call(client, "GET", "/business/status", 200)["mobile_max_quantity"] == 1

    complete(client, rows[0])
    detail = call(client, "GET", "/orders/" + receipts[0]["public_id"], 200)
    assert detail["payment_instructions"] == account
    pay(client, rows[0])
    assert call(client, "GET", "/orders/" + receipts[0]["public_id"], 200)["payment_instructions"] is None
    complete(client, rows[1])
    pay(client, rows[1], "BANK_TRANSFER")
    admin(client, "POST", f"/orders/{rows[2]['id']}/cancel", 200,
          {"reason": "검증", "expected_version": 1})
    complete(client, rows[3])
    admin(client, "POST", "/business/close-orders", 200)
    admin(client, "POST", "/business/close", 409)
    admin(client, "POST", "/business/close", 200, {"confirm_unpaid": True})
    admin(client, "PATCH", f"/menus/{menus[0]}", 200, {"price": 11000, "expected_version": 1})
    next_session = open_shop(client, {item: 4 for item in menus})
    assert next_session["business_date"] == first_session["business_date"]
    order(client, "next", {menus[0]: 1})
    date = first_session["business_date"]
    params = f"start_date={date}&end_date={date}&page_size=1"
    history = call(client, "GET", f"/admin/history?{params}", 200)
    assert len(history["items"]) == 1 and len(history["sessions"]) == 2
    assert history["summary"] == {
        "order_count": 5, "order_total": 19100, "paid_count": 2, "paid_total": 4700,
        "unpaid_count": 2, "unpaid_total": 11900, "cancelled_count": 1,
        "cancelled_total": 2500, "card_total": 2600, "bank_transfer_total": 2100,
    }
    page2 = call(client, "GET", f"/admin/history?{params}&page=2", 200)
    assert page2["summary"] == history["summary"]
    assert page2["items"][0]["items"][0]["unit_price"] == 1300
    one = call(client, "GET", f"/admin/history?date={date}&session_id={first_session['session_id']}", 200)
    assert one["summary"]["order_count"] == 4

    export = client.get(f"/api/admin/history.csv?{params}")
    assert export.status_code == 200 and export.content.startswith(b"\xef\xbb\xbf")
    assert date in export.headers["content-disposition"]
    reader = list(csv.DictReader(StringIO(export.content.decode("utf-8-sig"))))
    with sqlite3.connect(shop[1]) as db:
        db_orders = db.execute("""SELECT session_id,order_number,total_price,payment_status,payment_method
                                  FROM orders ORDER BY session_id DESC,order_number""").fetchall()
    assert [(int(row["회차"]), int(row["주문번호"]), int(row["금액(원)"]),
             row["결제상태"], row["결제수단"] or None) for row in reader] == db_orders
    assert any(row["품목"].startswith("'=검증,꼬치") for row in reader)
    assert receipts[0]["public_id"] not in export.text and account["bank_account"] not in export.text
    call(client, "GET", "/admin/history?start_date=2026-12-15", 422)
    with TestClient(main.app) as guest:
        call(guest, "GET", "/admin/history.csv", 401)
        call(guest, "GET", "/admin/events", 401)


def test_publish_committed_changes_only(shop):
    client, _, _, rows, _ = prepare(shop, [2700])
    calls = []

    def committed(kinds):
        with sqlite3.connect(shop[1]) as outside:
            count = outside.execute("SELECT count(*) FROM orders").fetchone()[0]
        calls.append((set(kinds), count))

    main.app.state.events.publish = committed
    menu_id = rows[0]["items"][0]["menu_id"]
    order(client, "first-0", {menu_id: 1})
    order(client, "failure", {menu_id: 12}, 409)
    status(client, rows[0], "RECEIVED", 1)
    assert calls == []
    order(client, "second", {menu_id: 1})
    assert calls == [({"orders", "inventory"}, 2)]
    status(client, rows[0], "COOKING", 1)
    status(client, rows[0], "COMPLETED", 2)
    pay(client, rows[0])
    assert calls[1:] == [({"orders"}, 2)] * 3


def test_hub_merges_signals_from_worker_thread():
    async def check():
        hub = EventHub()
        with hub.subscribe() as subscriber:
            await asyncio.to_thread(hub.publish, {"orders"})
            await asyncio.to_thread(hub.publish, {"inventory", "business"})
            await asyncio.to_thread(hub.publish, {"inventory"})
            assert subscriber.ready.qsize() == 1
            assert await hub.wait(subscriber, 0.1) == ("business", "inventory", "orders")
            assert await hub.wait(subscriber, 0.01) == ()
        assert not hub._subscribers

    asyncio.run(check())
