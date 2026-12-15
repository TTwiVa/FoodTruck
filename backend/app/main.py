from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.status import router
from app.core.config import database_path, production
from app.db.connection import engine_for, ready


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = engine_for(database_path())
    if production() and not ready(engine):
        raise RuntimeError("Database unavailable or migration required")
    app.state.engine = engine
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(lifespan=lifespan)
app.include_router(router)
