from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Path, Request, Response
from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection

from app.api.dependencies import admin_db, engine, public_db, request_db, same_origin, throttle
from app.core.errors import conflict
from app.db.transaction import versioned
from app.models.tables import admin_sessions, menus, order_items, orders
from app.schemas import ordering as payload
from app.services import ordering as service
from app.services.auth import COOKIE, SESSION_SECONDS, authenticate, issue_session, utc_now

from app.services.events import mark_changed

router = APIRouter(prefix="/api")
PublicDB = Annotated[Connection, Depends(public_db, scope="function")]
AdminDB = Annotated[Connection, Depends(admin_db, scope="function")]
Key = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9._:-]{1,128}$")]
ResourceId = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.get("/business/status")
def business_status(request: Request, db: PublicDB):
    throttle(request, "READ", 120)
    return service.business_status(db)


@router.get("/menus")
def public_menus(request: Request, db: PublicDB):
    throttle(request, "READ", 120)
    return service.menu_list(db, public=True)


@router.post("/orders", status_code=201)
def mobile_order(body: payload.OrderInput, key: Key, request: Request):
    throttle(request, "ORDER", 10)
    with request_db(request, write=True) as db:
        return service.create_order(db, "MOBILE", key, body.items)


@router.post("/admin/login")
def login(body: payload.Login, request: Request, response: Response):
    same_origin(request)
    throttle(request, "LOGIN", 5)
    token = issue_session(engine(request), body.password, request.cookies.get(COOKIE))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        samesite="lax", secure=request.app.state.production)
    return {"authenticated": True}


@router.post("/admin/logout")
def logout(request: Request, response: Response):
    same_origin(request)
    with request_db(request, write=True) as db:
        active = authenticate(db, request.cookies.get(COOKIE))
        db.execute(update(admin_sessions).where(admin_sessions.c.id == active["id"])
                   .values(revoked_at=utc_now()))
    response.delete_cookie(COOKIE, httponly=True, samesite="lax", secure=request.app.state.production)
    return {"authenticated": False}


@router.get("/admin/me")
def me(db: AdminDB):
    return {"id": 1, "authenticated": True}


@router.get("/admin/menus")
def admin_menus(db: AdminDB):
    return service.menu_list(db, public=False)


@router.post("/admin/menus", status_code=201)
def create_menu(body: payload.MenuInput, db: AdminDB):
    menu_id = db.execute(insert(menus).values(**body.model_dump())).inserted_primary_key[0]
    mark_changed(db, "inventory")
    return dict(service.get_row(db, menus, menu_id))


@router.patch("/admin/menus/{id}")
def patch_menu(id: ResourceId, body: payload.MenuPatch, db: AdminDB):
    menu = service.get_row(db, menus, id)
    if menu["version"] != body.expected_version:
        raise conflict()
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    if any(menu[key] != value for key, value in changes.items()):
        versioned(db, menus, (menus.c.id == id,), body.expected_version, **changes)
        mark_changed(db, "inventory")
    return dict(service.get_row(db, menus, id))


@router.patch("/admin/inventory/{menuId}")
def inventory(menuId: ResourceId, body: payload.Inventory, db: AdminDB):
    return service.adjust_stock(db, menuId, body)


@router.post("/admin/business/open", status_code=201)
def open_business(body: payload.OpenBusiness, db: AdminDB):
    return service.open_business(db, body.inventory)


@router.patch("/admin/business/mobile")
def mobile(body: payload.Mobile, db: AdminDB):
    return service.change_business(db, "mobile", mobile=body.mobile_enabled)


@router.post("/admin/business/close-orders")
def close_orders(db: AdminDB):
    return service.change_business(db, "close-orders")


@router.post("/admin/business/close")
def close_business(db: AdminDB, body: payload.CloseBusiness | None = None):
    return service.change_business(
        db, "close", confirm_unpaid=bool(body and body.confirm_unpaid),
        confirmed_unpaid_ids=body.confirmed_unpaid_ids if body else None,
    )


@router.get("/admin/orders")
def admin_orders(db: AdminDB, status: Literal["RECEIVED", "COOKING", "COMPLETED", "CANCELLED"] | None = None):
    session = service.active_session(db)
    if session is None:
        return {"session_id": None, "items": []}
    criteria = [orders.c.session_id == session["id"]]
    if status:
        criteria.append(orders.c.status == status)
    rows = db.execute(select(orders).where(*criteria).order_by(orders.c.order_number)).mappings()
    items = []
    for row in rows:
        detail = dict(row)
        detail.pop("public_id")
        detail["items"] = [dict(item) for item in db.execute(
            select(order_items).where(order_items.c.order_id == row["id"]).order_by(order_items.c.id)
        ).mappings()]
        items.append(detail)
    return {"session_id": session["id"], "items": items}


@router.post("/admin/orders", status_code=201)
def walk_in(body: payload.OrderInput, key: Key, db: AdminDB):
    return service.create_order(db, "WALK_IN", key, body.items)


@router.patch("/admin/orders/{id}/status")
def order_status(id: ResourceId, body: payload.StatusChange, db: AdminDB):
    return service.change_order(db, id, body)


@router.post("/admin/orders/{id}/cancel")
def cancel_order(id: ResourceId, body: payload.Cancel, db: AdminDB):
    return service.change_order(db, id, body, cancel=True)
