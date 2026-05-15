from __future__ import annotations

from typing import Final

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, Response


DEFAULT_MAX_BODY_BYTES: Final[int] = 1_000_000  # 1 MB for MVP


class MaxBodySizeMiddleware:
    """
    Basic DoS protection: reject too large request bodies.

    Important: this middleware must NOT read the full body into memory just to
    enforce the limit. It enforces the limit while streaming the request body.
    """

    def __init__(self, app, max_body_bytes: int = DEFAULT_MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        cl = headers.get("content-length")
        if cl is not None:
            try:
                if int(cl) > self.max_body_bytes:
                    await PlainTextResponse("Request too large", status_code=413)(scope, receive, send)
                    return
            except ValueError:
                await PlainTextResponse("Bad Content-Length", status_code=400)(scope, receive, send)
                return

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] != "http.request":
                return message

            body = message.get("body", b"")
            received += len(body)
            if received > self.max_body_bytes:
                # Stop processing early: return 413 to the client.
                raise _MaxBodyExceeded
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _MaxBodyExceeded:
            await PlainTextResponse("Request too large", status_code=413)(scope, receive, send)


class _MaxBodyExceeded(Exception):
    pass


class SecurityHeadersMiddleware:
    """Adds minimal security headers for UI/API responses."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                hdrs = Headers(raw=message.get("headers", []))
                # `Headers` is immutable-like; create a mutable list of (k,v).
                raw = list(message.get("headers", []))

                def _setdefault(k: str, v: str) -> None:
                    nonlocal raw
                    if hdrs.get(k) is None:
                        raw.append((k.encode("latin-1"), v.encode("latin-1")))

                _setdefault("X-Content-Type-Options", "nosniff")
                _setdefault("X-Frame-Options", "DENY")
                _setdefault("Referrer-Policy", "no-referrer")
                _setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
                path = scope.get("path") or ""
                # Redoc loads assets from CDN and uses inline boot code.
                if path.startswith("/redoc"):
                    csp = (
                        "default-src 'self'; "
                        "script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
                        "style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
                        "img-src 'self' https://fastapi.tiangolo.com https://cdn.jsdelivr.net data:; "
                        "connect-src 'self'; "
                        "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
                    )
                else:
                    csp = (
                        "default-src 'self'; script-src 'self'; style-src 'self'; "
                        "img-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
                    )
                _setdefault("Content-Security-Policy", csp)
                message["headers"] = raw
            await send(message)

        await self.app(scope, receive, send_with_headers)

