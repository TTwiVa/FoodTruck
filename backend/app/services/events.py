import asyncio
from contextlib import contextmanager
from threading import Lock

from app.core.errors import ApiError


def mark_changed(db, *kinds):
    db.info.setdefault("changed", set()).update(kinds)


class Subscription:
    def __init__(self, loop):
        self.loop = loop
        self.ready = asyncio.Queue(maxsize=1)
        self.pending = set()

    def wake(self):
        self.ready.put_nowait(None)


class EventHub:
    def __init__(self):
        self._subscribers = set()
        self._lock = Lock()

    @contextmanager
    def subscribe(self):
        subscriber = Subscription(asyncio.get_running_loop())
        with self._lock:
            if len(self._subscribers) >= 32:
                raise ApiError(503, "STREAM_LIMIT", "실시간 연결 수가 가득 찼습니다.")
            self._subscribers.add(subscriber)
        try:
            yield subscriber
        finally:
            with self._lock:
                self._subscribers.remove(subscriber)

    def publish(self, kinds):
        if not kinds:
            return
        with self._lock:
            for subscriber in self._subscribers:
                notify = not subscriber.pending
                subscriber.pending.update(kinds)
                if notify:
                    subscriber.loop.call_soon_threadsafe(subscriber.wake)

    async def wait(self, subscriber, timeout):
        try:
            async with asyncio.timeout(timeout):
                await subscriber.ready.get()
        except TimeoutError:
            return ()
        with self._lock:
            kinds = tuple(sorted(subscriber.pending))
            subscriber.pending.clear()
            return kinds
