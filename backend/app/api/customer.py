from fastapi import APIRouter, Request
from sqlalchemy import select

from app.api.dependencies import engine, throttle
from app.core.errors import missing
from app.db.transaction import transaction
from app.models.tables import business_sessions, order_items, orders, shop_settings
from app.schemas.ordering import IntId, Payload

router = APIRouter(prefix="/api")


class Lookup(Payload):
    session_id: IntId
    order_number: IntId


@router.get("/business/sessions")
def recent_sessions(request: Request):
    throttle(request, "READ", 120)
    fields = business_sessions.c
    statement = select(
        fields.id.label("session_id"), fields.business_date, fields.status,
    ).order_by((fields.status != "CLOSED").desc(), fields.id.desc()).limit(10)
    with transaction(engine(request)) as db:
        return {"items": [dict(row) for row in db.execute(statement).mappings()]}


@router.post("/orders/lookup")
def lookup_order(body: Lookup, request: Request):
    throttle(request, "LOOKUP", 30)
    with transaction(engine(request)) as db:
        row = db.execute(select(orders.c.order_number, orders.c.status).where(
            orders.c.session_id == body.session_id, orders.c.order_number == body.order_number,
        )).mappings().one_or_none()
        if row is None:
            raise missing()
        return dict(row)


@router.get("/orders/{publicId}")
def order_details(publicId: str, request: Request):
    throttle(request, "READ", 120)
    if len(publicId) < 22 or len(publicId) > 128:
        raise missing()
    with transaction(engine(request)) as db:
        order = db.execute(select(orders).where(
            orders.c.public_id == publicId,
        )).mappings().one_or_none()
        if order is None:
            raise missing()
        fields = order_items.c
        items = db.execute(select(
            fields.menu_name, fields.unit_label, fields.unit_price, fields.quantity,
        ).where(fields.order_id == order["id"]).order_by(fields.id)).mappings()
        payment_instructions = None
        if order["status"] == "COMPLETED" and order["payment_status"] == "UNPAID":
            bank_fields = shop_settings.c
            account = db.execute(select(
                bank_fields.bank_name, bank_fields.bank_account, bank_fields.account_holder,
            )).mappings().one_or_none()
            if account and all(account.values()):
                payment_instructions = dict(account)
        result = {key: order[key] for key in (
            "order_number", "status", "payment_status", "total_price", "version",
        )}
        return {**result, "items": [dict(item) for item in items],
                "payment_instructions": payment_instructions}
