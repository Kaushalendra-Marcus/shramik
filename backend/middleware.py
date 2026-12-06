"""HTTP hardening: request ids, limits, security headers and staff audit."""

from __future__ import annotations

import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.config import MAX_JSON_BYTES, RATE_LIMIT_ENABLED
from backend.services import audit

RATE_LIMITS: tuple[tuple[str, int, int], ...] = (
    ("/api/auth/otp/request", 8, 300),
    ("/api/auth/otp/verify", 15, 300),
    ("/api/chat", 90, 60),
    ("/api/workers", 240, 60),
    ("/api/staff", 300, 60),
    ("/api", 600, 60),
)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.started_at = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Server-Timing"] = (
            f"app;dur={(time.perf_counter() - request.state.started_at) * 1000:.1f}"
        )
        return response


class BodyLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH"}:
            raw_length = request.headers.get("content-length")
            if raw_length:
                try:
                    length = int(raw_length)
                except ValueError:
                    return JSONResponse({"detail": "invalid content-length"}, status_code=400)
                limit = MAX_JSON_BYTES
                if request.url.path.endswith("/upload"):
                    from backend.config import MAX_UPLOAD_BYTES

                    limit = MAX_UPLOAD_BYTES + 1024
                if length > limit:
                    return JSONResponse(
                        {"detail": "request body too large"},
                        status_code=413,
                        headers={"X-Request-ID": request.state.request_id},
                    )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(self), microphone=(self), geolocation=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self' https: wss:; font-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _limit_for(self, path: str) -> tuple[int, int]:
        for prefix, limit, window in RATE_LIMITS:
            if path.startswith(prefix):
                return limit, window
        return 600, 60

    def _allow(self, key: str, limit: int, window: int) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            bucket = self._events[key]
            cutoff = now - window
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry = max(1, int(window - (now - bucket[0])))
                return False, retry
            bucket.append(now)
            return True, 0

    async def dispatch(self, request: Request, call_next):
        if not RATE_LIMIT_ENABLED or request.url.path.startswith("/static/"):
            return await call_next(request)
        path = request.url.path
        limit, window = self._limit_for(path)
        key = f"{_client_ip(request)}:{path.split('/')[2] if path.count('/') > 2 else path}"
        allowed, retry = self._allow(key, limit, window)
        if not allowed:
            return JSONResponse(
                {"detail": "rate limit exceeded", "request_id": request.state.request_id},
                status_code=429,
                headers={"Retry-After": str(retry), "X-Request-ID": request.state.request_id},
            )
        return await call_next(request)


class StaffAuditMiddleware(BaseHTTPMiddleware):
    """Record every staff read of a worker record."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        principal = getattr(request.state, "staff", None)
        if (
            principal
            and request.method == "GET"
            and request.url.path.startswith("/api/staff")
            and not request.url.path.endswith("/audit/verify")
        ):
            parts = request.url.path.strip("/").split("/")
            subject_id = (
                parts[3]
                if len(parts) >= 4 and parts[1] == "staff" and parts[2] == "workers"
                else None
            )
            audit.record_safely(
                "staff.record.read",
                actor_type="staff",
                actor_id=principal.id,
                subject_type="worker" if subject_id else None,
                subject_id=subject_id,
                action="read",
                request_id=getattr(request.state, "request_id", None),
                ip_prefix=_client_ip(request),
                payload={"path": request.url.path, "role": principal.role},
            )
        return response
