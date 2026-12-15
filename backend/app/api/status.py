from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.db.connection import ready

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def readiness(request: Request):
    if not ready(request.app.state.engine):
        return JSONResponse(
            {"error": {"code": "NOT_READY", "message": "데이터베이스를 확인하세요."}},
            status_code=503,
        )
    return {"status": "ready"}
