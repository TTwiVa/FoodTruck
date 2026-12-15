import argparse
from getpass import getpass
import os

from sqlalchemy import insert, select

from app.core.config import database_path, production
from app.core.errors import ApiError
from app.db.connection import engine_for, ready
from app.db.transaction import transaction
from app.models.tables import menus
from app.services.auth import set_password


def main():
    parser = argparse.ArgumentParser(description="FoodTruck management")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-admin")
    commands.add_parser("reset-admin-password")
    commands.add_parser("seed-development")
    commands.add_parser("backup").add_argument("--output", required=True)
    commands.add_parser("check-db").add_argument("--path", required=True)
    args = parser.parse_args()
    if args.command in {"backup", "check-db"}:
        parser.error("This command is planned for Phase 5")
    if args.command == "seed-development" and os.getenv("APP_ENV") != "development":
        parser.error("Seed data is available only in development")
    production()
    engine = engine_for(database_path())
    if not ready(engine):
        parser.error("Run alembic upgrade head first")
    try:
        if args.command == "seed-development":
            with transaction(engine, write=True) as db:
                if db.scalar(select(menus.c.id).limit(1)) is not None:
                    parser.error("Seed requires an empty menu table")
                db.execute(insert(menus), [
                    dict(name=f"예시 {name} 양꼬치", unit_label="1꼬치", price=2000, display_order=index)
                    for index, name in enumerate(("기본", "매운", "마라", "소금", "특제"), start=1)
                ])
        else:
            if not os.isatty(0):
                parser.error("A terminal is required for password entry")
            password = getpass("New password: ")
            if password != getpass("Confirm password: "):
                parser.error("Passwords do not match")
            set_password(engine, password, reset=args.command == "reset-admin-password")
    except ApiError as exc:
        parser.error(exc.message)
    print("OK")


if __name__ == "__main__":
    main()
