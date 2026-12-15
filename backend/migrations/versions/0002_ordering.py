"""Create the Phase 2 ordering schema."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    metadata = sa.MetaData()

    menus = sa.Table(
        "menus", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("unit_label", sa.String, nullable=False),
        sa.Column("price", sa.Integer, nullable=False),
        sa.Column("active", sa.Boolean(create_constraint=True, name="active_boolean"), nullable=False, server_default="1"),
        sa.Column("display_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.CheckConstraint("price >= 0 AND version >= 1"),
    )

    business_sessions = sa.Table(
        "business_sessions", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("mobile_enabled", sa.Boolean(create_constraint=True, name="mobile_enabled_boolean"), nullable=False, server_default="1"),
        sa.Column("next_order_number", sa.Integer, nullable=False, server_default="1"),
        sa.Column("opened_at", sa.String, nullable=False),
        sa.Column("closing_at", sa.String),
        sa.Column("closed_at", sa.String),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.CheckConstraint("status IN ('OPEN','CLOSING','CLOSED')"),
        sa.CheckConstraint("next_order_number >= 1 AND version >= 1"),
    )

    menu_inventory = sa.Table(
        "menu_inventory", metadata,
        sa.Column("session_id", sa.Integer, sa.ForeignKey("business_sessions.id"), primary_key=True),
        sa.Column("menu_id", sa.Integer, sa.ForeignKey("menus.id"), primary_key=True),
        sa.Column("initial_quantity", sa.Integer, nullable=False),
        sa.Column("remaining_quantity", sa.Integer, nullable=False),
        sa.Column("manual_sold_out", sa.Boolean(create_constraint=True, name="manual_sold_out_boolean"), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("updated_at", sa.String, nullable=False),
        sa.CheckConstraint("initial_quantity >= 0 AND remaining_quantity >= 0 AND version >= 1"),
    )

    admins = sa.Table(
        "admins", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("password_hash", sa.String, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.CheckConstraint("id = 1"),
    )

    admin_sessions = sa.Table(
        "admin_sessions", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("admin_id", sa.Integer, sa.ForeignKey("admins.id"), nullable=False),
        sa.Column("token_hash", sa.String, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("expires_at", sa.String, nullable=False),
        sa.Column("revoked_at", sa.String),
        sa.UniqueConstraint("token_hash"),
    )

    orders = sa.Table(
        "orders", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("public_id", sa.String, nullable=False),
        sa.Column("session_id", sa.Integer, sa.ForeignKey("business_sessions.id"), nullable=False),
        sa.Column("order_number", sa.Integer, nullable=False),
        sa.Column("source", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("payment_status", sa.String, nullable=False),
        sa.Column("payment_method", sa.String),
        sa.Column("total_price", sa.Integer, nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("cooking_at", sa.String),
        sa.Column("completed_at", sa.String),
        sa.Column("cancelled_at", sa.String),
        sa.Column("cancel_reason", sa.String),
        sa.Column("paid_at", sa.String),
        sa.Column("paid_by", sa.Integer, sa.ForeignKey("admins.id")),
        sa.UniqueConstraint("public_id"),
        sa.UniqueConstraint("session_id", "order_number"),
        sa.CheckConstraint("source IN ('WALK_IN','MOBILE')"),
        sa.CheckConstraint("status IN ('RECEIVED','COOKING','COMPLETED','CANCELLED')"),
        sa.CheckConstraint("payment_status IN ('UNPAID','PAID','VOID')"),
        sa.CheckConstraint("payment_method IN ('BANK_TRANSFER','CARD')"),
        sa.CheckConstraint("order_number >= 1 AND total_price >= 0 AND version >= 1"),
    )

    order_items = sa.Table(
        "order_items", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("order_id", sa.Integer, sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("menu_id", sa.Integer, sa.ForeignKey("menus.id"), nullable=False),
        sa.Column("menu_name", sa.String, nullable=False),
        sa.Column("unit_label", sa.String, nullable=False),
        sa.Column("unit_price", sa.Integer, nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.UniqueConstraint("order_id", "menu_id"),
        sa.CheckConstraint("quantity > 0 AND unit_price >= 0"),
    )

    idempotency_keys = sa.Table(
        "idempotency_keys", metadata,
        sa.Column("scope", sa.String, primary_key=True),
        sa.Column("key", sa.String, primary_key=True),
        sa.Column("request_hash", sa.String, nullable=False),
        sa.Column("order_id", sa.Integer, sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
    )

    order_events = sa.Table(
        "order_events", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("order_id", sa.Integer, sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("actor_type", sa.String, nullable=False),
        sa.Column("action", sa.String, nullable=False),
        sa.Column("before_state", sa.String),
        sa.Column("after_state", sa.String, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.CheckConstraint("actor_type IN ('ADMIN','CUSTOMER')"),
    )

    inventory_adjustments = sa.Table(
        "inventory_adjustments", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("session_id", sa.Integer, nullable=False),
        sa.Column("menu_id", sa.Integer, nullable=False),
        sa.Column("delta", sa.Integer, nullable=False),
        sa.Column("reason", sa.String, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.ForeignKeyConstraint(["session_id", "menu_id"], ["menu_inventory.session_id", "menu_inventory.menu_id"]),
    )

    shop_settings = sa.Table(
        "shop_settings", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("bank_name", sa.String),
        sa.Column("bank_account", sa.String),
        sa.Column("account_holder", sa.String),
        sa.Column("mobile_max_quantity", sa.Integer, nullable=False, server_default="20"),
        sa.CheckConstraint("id = 1 AND mobile_max_quantity >= 1"),
    )

    sa.Index("uq_active_business_session", business_sessions.c.status.in_(("OPEN", "CLOSING")), unique=True,
             sqlite_where=business_sessions.c.status.in_(("OPEN", "CLOSING")),
             _table=business_sessions)
    sa.Index("ix_orders_session_status", orders.c.session_id, orders.c.status)
    sa.Index("ix_order_events_order_id", order_events.c.order_id, order_events.c.id)
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    raise RuntimeError("Downgrading would delete ordering data")
