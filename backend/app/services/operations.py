import csv
from tempfile import SpooledTemporaryFile
from io import TextIOWrapper

from sqlalchemy import and_, case, func, insert, select, update

from app.core.errors import conflict, invalid
from app.db.transaction import versioned
from app.models.tables import business_sessions, order_items, orders, shop_settings
from app.services.events import mark_changed
from app.services.ordering import active_session, event, get_row, now_utc, order_state


def record_payment(db, order_id, body):
    order = get_row(db, orders, order_id)
    if order["version"] != body.expected_version:
        raise conflict()
    session = get_row(db, business_sessions, order["session_id"])
    if session["status"] == "CLOSED":
        raise conflict("BUSINESS_CLOSED", "종료된 영업 회차입니다.")
    if order["status"] != "COMPLETED" or order["payment_status"] != "UNPAID":
        raise conflict("PAYMENT_NOT_ALLOWED", "조리 완료된 미결제 주문만 기록할 수 있습니다.")
    now = now_utc()
    versioned(db, orders, (orders.c.id == order_id,), body.expected_version,
              payment_status="PAID", payment_method=body.method, paid_at=now,
              paid_by=db.info["admin_id"])
    event(db, order_id, "ADMIN", "PAYMENT_RECORDED", "UNPAID", "PAID", now)
    mark_changed(db, "orders")
    return {**order_state(get_row(db, orders, order_id)), "payment_method": body.method,
            "paid_at": now, "paid_by": db.info["admin_id"], "total_price": order["total_price"]}


def closing_review(db):
    session = active_session(db)
    empty = {"session_id": None, "pending_count": 0, "unpaid": [], "unpaid_total": 0}
    if session is None:
        return empty
    column = orders.c
    pending = db.scalar(select(func.count()).select_from(orders).where(
        column.session_id == session["id"], column.status.in_(("RECEIVED", "COOKING")),
    ))
    unpaid = db.execute(select(column.id, column.order_number, column.total_price).where(
        column.session_id == session["id"], column.status == "COMPLETED",
        column.payment_status == "UNPAID",
    ).order_by(column.order_number)).mappings()
    items = [dict(row) for row in unpaid]
    return {"session_id": session["id"], "pending_count": pending, "unpaid": items,
            "unpaid_total": sum(row["total_price"] for row in items)}


def settings(db):
    table = shop_settings.c
    row = db.execute(select(table.bank_name, table.bank_account, table.account_holder,
                            table.mobile_max_quantity).where(table.id == 1)).mappings().one_or_none()
    if row is not None:
        return dict(row)
    return dict(bank_name=None, bank_account=None, account_holder=None, mobile_max_quantity=20)


def update_settings(db, body):
    previous = settings(db)
    values = {**previous, **body.model_dump(exclude_unset=True)}
    account = [values[key] for key in ("bank_name", "bank_account", "account_holder")]
    if any(account) and not all(account):
        raise invalid("은행명, 계좌번호, 예금주를 모두 입력하거나 모두 비워 주세요.")
    if previous == values:
        return previous
    if db.scalar(select(shop_settings.c.id).where(shop_settings.c.id == 1)) is None:
        db.execute(insert(shop_settings).values(id=1, **values))
    else:
        db.execute(update(shop_settings).where(shop_settings.c.id == 1).values(**values))
    mark_changed(db, "business")
    return values


def session_filters(query):
    date = business_sessions.c.business_date
    if query.date:
        return (date == query.date,)
    return tuple(clause for clause in (
        date >= query.start_date if query.start_date else None,
        date <= query.end_date if query.end_date else None,
    ) if clause is not None)


def filtered_orders(query):
    filters = session_filters(query)
    if query.session_id:
        filters += (orders.c.session_id == query.session_id,)
    return orders.join(business_sessions, business_sessions.c.id == orders.c.session_id), filters


def purchase_summary(db, source, filters):
    column = orders.c
    cancelled = column.status == "CANCELLED"
    paid = and_(column.payment_status == "PAID", ~cancelled)
    unpaid = and_(column.payment_status == "UNPAID", ~cancelled)

    def sum_where(condition, value, name):
        return func.coalesce(func.sum(case((condition, value), else_=0)), 0).label(name)

    row = db.execute(select(
        func.count().label("order_count"),
        sum_where(paid, 1, "paid_count"),
        sum_where(unpaid, 1, "unpaid_count"),
        sum_where(cancelled, 1, "cancelled_count"),
        func.coalesce(func.sum(column.total_price), 0).label("order_total"),
        sum_where(paid, column.total_price, "paid_total"),
        sum_where(unpaid, column.total_price, "unpaid_total"),
        sum_where(cancelled, column.total_price, "cancelled_total"),
        sum_where(paid & (column.payment_method == "CARD"), column.total_price, "card_total"),
        sum_where(paid & (column.payment_method == "BANK_TRANSFER"), column.total_price, "bank_transfer_total"),
    ).select_from(source).where(*filters)).mappings().one()
    return dict(row)


def history_rows(source, filters):
    column = orders.c
    return select(
        column.id, column.session_id, business_sessions.c.business_date, column.order_number,
        column.source, column.status, column.payment_status, column.payment_method,
        column.total_price, column.created_at, column.cooking_at, column.completed_at,
        column.paid_at, column.cancelled_at,
    ).select_from(source).where(*filters).order_by(
        business_sessions.c.business_date.desc(), column.session_id.desc(), column.order_number,
    )


def with_items(db, rows):
    records = [dict(row, items=[]) for row in rows]
    by_id = {record["id"]: record for record in records}
    if by_id:
        fields = order_items.c
        statement = select(fields.order_id, fields.menu_name, fields.unit_label, fields.unit_price,
                           fields.quantity).where(fields.order_id.in_(list(by_id))).order_by(fields.id)
        for item in db.execute(statement).mappings():
            snapshot = dict(item)
            by_id[snapshot.pop("order_id")]["items"].append(snapshot)
    return records


def history(db, query):
    source, filters = filtered_orders(query)
    summary = purchase_summary(db, source, filters)
    rows = db.execute(history_rows(source, filters).offset((query.page - 1) * query.page_size)
                      .limit(query.page_size)).mappings()
    table = business_sessions.c
    sessions = db.execute(select(table.id.label("session_id"), table.business_date, table.status)
                          .where(*session_filters(query))
                          .order_by(table.business_date.desc(), table.id.desc())).mappings()
    return {"items": with_items(db, rows), "summary": summary, "page": query.page,
            "page_size": query.page_size, "sessions": [dict(row) for row in sessions]}


def safe_cell(value):
    if isinstance(value, str):
        stripped = value.lstrip()
        if value.startswith(("\t", "\r", "\n")) or stripped.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
            return "'" + value
    return value


def history_csv(db, query):
    source, filters = filtered_orders(query)
    output = SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    text = TextIOWrapper(output, encoding="utf-8-sig", newline="")
    columns = ("business_date", "session_id", "order_number", "source", "status",
               "payment_status", "payment_method", "total_price", "created_at", "cooking_at",
               "completed_at", "paid_at", "cancelled_at")
    try:
        writer = csv.writer(text)
        writer.writerow(("영업일", "회차", "주문번호", "접수경로", "조리상태", "결제상태", "결제수단",
                         "금액(원)", "접수(UTC)", "조리(UTC)", "완료(UTC)", "결제(UTC)", "취소(UTC)", "품목"))
        rows = db.execute(history_rows(source, filters)).mappings()
        for batch in rows.partitions(100):
            for order in with_items(db, batch):
                items = " | ".join(
                    f"{item['menu_name']} ({item['unit_label']}) × {item['quantity']} @ {item['unit_price']}원"
                    for item in order["items"]
                )
                writer.writerow([*(safe_cell(order[column]) for column in columns), safe_cell(items)])
        text.flush()
        output = text.detach()
        output.seek(0)
        return output
    except BaseException:
        text.close()
        raise
