import asyncio

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from app.api.dependencies import engine
from app.core.errors import ApiError
from app.db.transaction import transaction
from app.services.auth import COOKIE, authenticate

router = APIRouter(prefix="/api/admin")
HEARTBEAT_SECONDS = 20
SESSION_CHECK_SECONDS = 2


def verify(db_engine, token):
    with transaction(db_engine) as db:
        authenticate(db, token)


# Subscribe before sending the opening frame. StreamingResponse starts the
# generator only after sending headers, so capacity and cleanup live here.
class AdminEventStream(StreamingResponse):
    def __init__(self, hub, db_engine, token):
        self.hub = hub
        self.db_engine = db_engine
        self.token = token
        super().__init__(iter(()), media_type="text/event-stream",
                         headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def __call__(self, scope, receive, send):
        with self.hub.subscribe() as subscriber:
            self.body_iterator = self.frames(subscriber)
            await super().__call__(scope, receive, send)

    async def frames(self, subscriber):
        yield "retry: 3000\n\n"
        loop = asyncio.get_running_loop()
        heartbeat = loop.time() + HEARTBEAT_SECONDS
        while True:
            delay = max(0, min(SESSION_CHECK_SECONDS, heartbeat - loop.time()))
            kinds = await self.hub.wait(subscriber, delay)
            try:
                await run_in_threadpool(verify, self.db_engine, self.token)
            except ApiError:
                return
            if kinds:
                yield "".join(f'event: changed\ndata: {{"kind":"{kind}"}}\n\n' for kind in kinds)
            if loop.time() >= heartbeat:
                yield ": heartbeat\n\n"
                heartbeat = loop.time() + HEARTBEAT_SECONDS


@router.get("/events")
def admin_events(request: Request):
    db_engine = engine(request)
    token = request.cookies.get(COOKIE)
    verify(db_engine, token)
    return AdminEventStream(request.app.state.events, db_engine, token)
