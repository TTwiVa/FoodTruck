from starlette.responses import JSONResponse


def error_response(status, code, message):
    headers = {"Retry-After": "5"} if status == 503 else None
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers=headers)


class ApiTransport:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        async def no_cache(message):
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                if scope["path"] != "/api/admin/events" or message["status"] != 200:
                    headers.append((b"cache-control", b"no-store"))
            await send(message)

        if scope["method"] in ("POST", "PATCH"):
            chunks = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunks.extend(message.get("body", b""))
                if len(chunks) > 32 * 1024:
                    await error_response(413, "BODY_TOO_LARGE", "요청 본문이 너무 큽니다.")(
                        scope, receive, no_cache
                    )
                    return
                if not message.get("more_body"):
                    break

            async def replay():
                nonlocal chunks
                if chunks is None:
                    return await receive()
                body = bytes(chunks)
                chunks = None
                return {"type": "http.request", "body": body, "more_body": False}

            await self.app(scope, replay, no_cache)
        else:
            await self.app(scope, receive, no_cache)
