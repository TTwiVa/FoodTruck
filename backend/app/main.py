from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.api.customer import router as customer_router
from app.api.dependencies import RateLimits
from app.api.events import router as events_router
from app.api.operations import router as operations_router
from app.api.ordering import router as ordering_router
from app.api.status import router as status_router
from app.api.transport import ApiTransport, error_response
from app.core.config import database_path, production
from app.core.errors import ApiError
from app.db.connection import engine_for, ready
from app.services.events import EventHub


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = engine_for(database_path())
    app.state.production = production()
    if app.state.production and not ready(engine):
        raise RuntimeError("Database unavailable or migration required")
    app.state.engine = engine
    app.state.rates = RateLimits()
    app.state.events = EventHub()
    try:
        yield
    finally:
        engine.dispose()


development = os.getenv("APP_ENV") == "development"
app = FastAPI(lifespan=lifespan, docs_url="/api/docs" if development else None,
              openapi_url="/api/openapi.json" if development else None, redoc_url=None,
              swagger_ui_oauth2_redirect_url=None)
app.add_middleware(ApiTransport)
app.include_router(status_router)
app.include_router(ordering_router)
app.include_router(customer_router)
app.include_router(events_router)
app.include_router(operations_router)


@app.exception_handler(ApiError)
async def api_error(request, exc):
    return error_response(exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def bad_payload(request, exc):
    return error_response(422, "INVALID_INPUT", "요청 형식을 확인하세요.")


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
    return error_response(exc.status_code, code, "요청을 처리할 수 없습니다.")
