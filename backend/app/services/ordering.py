from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
import json
from secrets import token_urlsafe

from sqlalchemy import insert, select, update

from app.core.errors import conflict, invalid, missing
from app.db.transaction import take_stock, versioned
from app.models.tables import (
    business_sessions, idempotency_keys, inventory_adjustments, menu_inventory,
    menus, order_events, order_items, orders, shop_settings,
)


from app.services.events import mark_changed


def now_utc():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def active_session(db):
    return db.execute(select(business_sessions).where(
        business_sessions.c.status.in_(("OPEN", "CLOSING"))
    )).mappings().one_or_none()


def mobile_max_quantity(db):
    return db.scalar(select(shop_settings.c.mobile_max_quantity)) or 20


def business_status(db):
    session = active_session(db)
    return {
        "session_id": session["id"] if session else None,
        "business_date": session["business_date"] if session else None,
        "status": session["status"] if session else "CLOSED",
        "mobile_enabled": bool(session and session["status"] == "OPEN" and session["mobile_enabled"]),
        "mobile_max_quantity": mobile_max_quantity(db),
    }


def menu_list(db, *, public):
    session = active_session(db)
    session_id = session["id"] if session else None
    statement = select(menus, menu_inventory.c.remaining_quantity,
                       menu_inventory.c.manual_sold_out,
                       menu_inventory.c.version.label("inventory_version")).outerjoin(
        menu_inventory, (menus.c.id == menu_inventory.c.menu_id)
        & (menu_inventory.c.session_id == session_id),
    ).order_by(menus.c.display_order, menus.c.id)
    if public:
        statement = statement.where(menus.c.active.is_(True))
    items = []
    for row in db.execute(statement).mappings():
        item = dict(row)
        item["sold_out"] = not row["remaining_quantity"] or bool(row["manual_sold_out"])
        if public:
            item.pop("inventory_version")
        items.append(item)
    return {"session_id": session_id, "items": items}


def get_row(db, table, key):
    row = db.execute(select(table).where(table.c.id == key)).mappings().one_or_none()
    if row is None:
        raise missing()
    return row


def open_business(db, inventory):
    if active_session(db):
        raise conflict("BUSINESS_ALREADY_ACTIVE")
    active_ids = set(db.scalars(select(menus.c.id).where(menus.c.active.is_(True))))
    stock = {item.menu_id: item.quantity for item in inventory}
    if not active_ids or stock.keys() != active_ids or len(stock) != len(inventory):
        raise invalid("활성 메뉴별 초기 재고를 한 번씩 입력하세요.")
    now = now_utc()
    business_date = datetime.fromisoformat(now).astimezone(timezone(timedelta(hours=9))).date()
    session_id = db.execute(insert(business_sessions).values(
        business_date=business_date, status="OPEN", opened_at=now,
    )).inserted_primary_key[0]
    db.execute(insert(menu_inventory), [
        dict(session_id=session_id, menu_id=menu_id, initial_quantity=quantity,
             remaining_quantity=quantity, updated_at=now)
        for menu_id, quantity in stock.items()
    ])
    mark_changed(db, "business", "inventory")
    return business_status(db)


def change_business(db, action, *, mobile=None, confirm_unpaid=False, confirmed_unpaid_ids=None):
    session = active_session(db)
    required = "CLOSING" if action == "close" else "OPEN"
    if not session or session["status"] != required:
        raise conflict("INVALID_BUSINESS_STATE")
    if action == "mobile":
        if session["mobile_enabled"] == mobile:
            return business_status(db)
        values = {"mobile_enabled": mobile}
    elif action == "close-orders":
        values = {"status": "CLOSING", "closing_at": now_utc(), "mobile_enabled": False}
    else:
        session_orders = orders.c.session_id == session["id"]
        if db.scalar(select(orders.c.id).where(
            session_orders, orders.c.status.in_(("RECEIVED", "COOKING"))
        ).limit(1)) is not None:
            raise conflict("ORDERS_IN_PROGRESS", "접수 또는 조리 중인 주문이 있습니다.")
        unpaid_ids = set(db.scalars(select(orders.c.id).where(
            session_orders, orders.c.status == "COMPLETED", orders.c.payment_status == "UNPAID",
        )))
        if confirmed_unpaid_ids is not None and set(confirmed_unpaid_ids) != unpaid_ids:
            raise conflict("UNPAID_ORDERS_CHANGED", "미결제 주문 목록이 바뀌었습니다. 다시 확인하세요.")
        if unpaid_ids and not confirm_unpaid:
            raise conflict("UNPAID_ORDERS", "미결제 주문을 확인하세요.")
        values = {"status": "CLOSED", "closed_at": now_utc()}
    versioned(db, business_sessions, (business_sessions.c.id == session["id"],),
              session["version"], **values)
    mark_changed(db, "business")
    if action == "close":
        return {"session_id": session["id"], "business_date": session["business_date"],
                "status": "CLOSED", "mobile_enabled": False}
    return business_status(db)


def adjust_stock(db, menu_id, body):
    session = active_session(db)
    if not session or session["status"] != "OPEN":
        raise conflict("BUSINESS_NOT_OPEN")
    table = menu_inventory
    conditions = (table.c.session_id == session["id"], table.c.menu_id == menu_id)
    row = db.execute(select(table).where(*conditions)).mappings().one_or_none()
    if row is None:
        raise missing()
    if row["version"] != body.expected_version:
        raise conflict()
    if not body.delta and body.manual_sold_out == row["manual_sold_out"]:
        return dict(row)
    remaining = row["remaining_quantity"] + body.delta
    if remaining < 0 or remaining > 10**9:
        raise conflict("INVALID_STOCK", "재고 수량 범위를 확인하세요.")
    now = now_utc()
    values = dict(remaining_quantity=remaining, updated_at=now)
    if body.manual_sold_out is not None:
        values["manual_sold_out"] = body.manual_sold_out
    versioned(db, table, conditions, body.expected_version, **values)
    db.execute(insert(inventory_adjustments).values(
        session_id=session["id"], menu_id=menu_id, delta=body.delta, reason=body.reason, created_at=now,
    ))
    mark_changed(db, "inventory")
    return dict(db.execute(select(table).where(*conditions)).mappings().one())


def order_receipt(order):
    return {key: order[key] for key in ("public_id", "order_number", "session_id", "status")}


def event(db, order_id, actor, action, before, after, now):
    db.execute(insert(order_events).values(order_id=order_id, actor_type=actor, action=action,
                                           before_state=before, after_state=after, created_at=now))


def create_order(db, source, key, items):
    quantities = sorted((item.menu_id, item.quantity) for item in items)
    request_hash = sha256(json.dumps(quantities, separators=(",", ":")).encode()).hexdigest()
    previous = db.execute(select(idempotency_keys).where(
        idempotency_keys.c.scope == source, idempotency_keys.c.key == key,
    )).mappings().one_or_none()
    if previous:
        if previous["request_hash"] != request_hash:
            raise conflict("IDEMPOTENCY_CONFLICT")
        return order_receipt(get_row(db, orders, previous["order_id"]))

    session = active_session(db)
    if not session or session["status"] != "OPEN":
        raise conflict("BUSINESS_NOT_OPEN")
    if source == "MOBILE":
        if not session["mobile_enabled"]:
            raise conflict("MOBILE_DISABLED")
        max_quantity = mobile_max_quantity(db)
        if sum(quantity for _, quantity in quantities) > max_quantity:
            raise invalid("모바일 주문의 최대 수량을 초과했습니다.")

    now = now_utc()
    snapshots = []
    for menu_id, quantity in quantities:
        menu = get_row(db, menus, menu_id)
        if not menu["active"]:
            raise conflict("OUT_OF_STOCK", "판매할 수 없는 메뉴입니다.")
        take_stock(db, menu_inventory, session["id"], menu_id, quantity, now)
        snapshots.append(dict(menu_id=menu_id, quantity=quantity, menu_name=menu["name"],
                              unit_label=menu["unit_label"], unit_price=menu["price"]))
    total = sum(item["quantity"] * item["unit_price"] for item in snapshots)
    if total > 2**63 - 1:
        raise invalid("주문 금액이 허용 범위를 초과했습니다.")
    number = session["next_order_number"]
    db.execute(update(business_sessions).where(business_sessions.c.id == session["id"])
               .values(next_order_number=number + 1))
    values = dict(public_id=token_urlsafe(24), session_id=session["id"], order_number=number,
                  source=source, status="RECEIVED", payment_status="UNPAID", total_price=total,
                  created_at=now)
    order_id = db.execute(insert(orders).values(**values)).inserted_primary_key[0]
    db.execute(insert(order_items), [dict(item, order_id=order_id) for item in snapshots])
    event(db, order_id, "CUSTOMER" if source == "MOBILE" else "ADMIN", "CREATED", None, "RECEIVED", now)
    db.execute(insert(idempotency_keys).values(scope=source, key=key, request_hash=request_hash,
                                                order_id=order_id, created_at=now))
    mark_changed(db, "orders", "inventory")
    return order_receipt(values)


def change_order(db, order_id, body, *, cancel=False):
    order = get_row(db, orders, order_id)
    previous = order["status"]
    if order["version"] != body.expected_version:
        raise conflict()
    if get_row(db, business_sessions, order["session_id"])["status"] == "CLOSED":
        raise conflict("BUSINESS_CLOSED")
    now = now_utc()
    if cancel:
        if order["payment_status"] != "UNPAID" or previous == "CANCELLED":
            raise conflict("INVALID_ORDER_STATE")
        target = "CANCELLED"
        values = dict(payment_status="VOID", cancel_reason=body.reason, cancelled_at=now)
        if previous == "RECEIVED":
            items = db.execute(select(order_items).where(order_items.c.order_id == order_id)).mappings()
            for item in items:
                table = menu_inventory
                db.execute(update(table).where(
                    table.c.session_id == order["session_id"], table.c.menu_id == item["menu_id"],
                ).values(remaining_quantity=table.c.remaining_quantity + item["quantity"],
                         version=table.c.version + 1, updated_at=now))
    else:
        target = body.status
        if target == previous:
            return order_state(order)
        if {"RECEIVED": "COOKING", "COOKING": "COMPLETED"}.get(previous) != target:
            raise conflict("INVALID_ORDER_STATE")
        values = {"cooking_at" if target == "COOKING" else "completed_at": now}
    versioned(db, orders, (orders.c.id == order_id,), body.expected_version, status=target, **values)
    event(db, order_id, "ADMIN", "CANCELLED" if cancel else "STATUS_CHANGED", previous, target, now)
    mark_changed(db, "orders")
    if cancel and previous == "RECEIVED":
        mark_changed(db, "inventory")
    return order_state(get_row(db, orders, order_id))


def order_state(order):
    return {key: order[key] for key in ("id", "order_number", "status", "payment_status", "version")}
