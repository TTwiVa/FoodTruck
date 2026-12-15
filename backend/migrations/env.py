from alembic import context

from app.core.config import database_path
from app.db.connection import engine_for

with engine_for(database_path(), migrate=True).connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
