from alembic import context

from app.core.config import database_path
from app.db.connection import engine_for
from app.db.transaction import transaction

with transaction(engine_for(database_path(), migrate=True), write=True) as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
