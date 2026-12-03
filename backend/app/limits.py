import asyncio
import time
from collections import deque
from ipaddress import ip_address
from math import ceil

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

MAX_BODY = 32 * 1024
PHOTO_PATH = "/api/ai/stylist/photo"
TRYON_PATH = "/api/ai/tryon"
MAX_PHOTO = 2 * 1024 * 1024


class LocalLimits:
    """Single-worker local service: one shared budget, independent of forwarded IP headers."""

    def __init__(self, app, settings):
        self.app = app
        self.settings = settings
        self.starts = deque()
        self.active = 0
        self.upload_starts = deque()
        self.upload_active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def reject(status, code, headers=None):
            await JSONResponse({"detail": code}, status, headers=headers)(scope, receive, send)

        peer = scope.get("client")
        headers = Headers(scope=scope)
        try:
            local = peer and (ip_address(peer[0]).is_loopback or
                              (self.settings.lan_host and peer[0] == self.settings.lan_client
                               and headers.get("host", "").split(":")[0] == self.settings.lan_host))
        except ValueError:
            local = False
        if not local:
            return await reject(403, "local_access_only")
        if scope["path"].startswith(TRYON_PATH + "/") and "origin" in headers:
            return await reject(403, "browser_access_disabled")
        photo = scope["path"] == PHOTO_PATH
        tryon = scope["path"] == TRYON_PATH
        if scope["method"] != "POST" or (not tryon and not photo and scope["path"] != "/api/ai/stylist"):
            return await self.app(scope, receive, send)

        if "origin" in headers:  # No browser clients at this stage.
            return await reject(403, "browser_access_disabled")
        media = "multipart/form-data" if tryon else "application/octet-stream" if photo else "application/json"
        limit = MAX_BODY + 4 + MAX_PHOTO if photo or tryon else MAX_BODY
        if headers.get("content-type", "").split(";")[0].strip().lower() != media:
            return await reject(415, "unsupported_content_type" if photo or tryon else "json_required")
        length = headers.get("content-length")
        if length is not None and (not length.isascii() or not length.isdigit() or len(length) > 10):
            return await reject(400, "invalid_content_length")
        if length is not None and int(length) > limit:
            return await reject(413, "body_too_large")

        now = time.monotonic()
        starts = self.upload_starts if tryon else self.starts
        while starts and starts[0] <= now - 60:
            starts.popleft()
        if len(starts) >= self.settings.requests_per_minute:
            return await reject(429, "rate_limited", {"Retry-After": str(max(1, ceil(60 + starts[0] - now)))})
        if (self.upload_active if tryon else self.active) >= self.settings.max_concurrent:
            return await reject(429, "tryon_upload_busy" if tryon else "stylist_busy", {"Retry-After": "1"})
        starts.append(now)
        if tryon:
            self.upload_active += 1
        else:
            self.active += 1
        size = 0
        read_deadline = asyncio.get_running_loop().time() + 10

        async def bounded_receive():
            nonlocal size
            try:
                async with asyncio.timeout_at(read_deadline):
                    event = await receive()
            except TimeoutError:
                raise HTTPException(408, "body_read_timeout") from None
            size += len(event.get("body", b""))
            if size > limit:
                raise HTTPException(413, "body_too_large")
            return event

        try:
            await self.app(scope, bounded_receive, send)
        finally:
            if tryon:
                self.upload_active -= 1
            else:
                self.active -= 1
