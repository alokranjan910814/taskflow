import time
import logging
import uuid
from typing import Callable

from fastapi import Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

logger = logging.getLogger("taskflow")


# ──────────────────────────────────────────────
# Request logging middleware
# ──────────────────────────────────────────────

class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Logs each request with method, path, status code, and duration."""

    def __init__(self, app: ASGIApp):
        super().__init__(app)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        request_id = str(uuid.uuid4())[:8]
        start = time.perf_counter()

        # Attach request ID for downstream use
        request.state.request_id = request_id

        response = await call_next(request)

        duration_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "[%s] %s %s → %d  (%.1f ms)",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )

        # Surface the request ID in the response headers
        response.headers["X-Request-ID"] = request_id
        return response


# ──────────────────────────────────────────────
# Rate limiting middleware (simple in-memory)
# ──────────────────────────────────────────────

class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Very simple token-bucket rate limiter keyed by client IP.
    Not suitable for multi-process deployments — use Redis there.
    """

    def __init__(self, app: ASGIApp, max_requests: int = 100, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, list[float]] = {}

    def _get_client_ip(self, request: Request) -> str:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip rate limiting for health-check endpoints
        if request.url.path in ("/health", "/"):
            return await call_next(request)

        ip = self._get_client_ip(request)
        now = time.time()
        window_start = now - self.window_seconds

        # Clean old timestamps
        timestamps = self._buckets.get(ip, [])
        timestamps = [t for t in timestamps if t > window_start]

        if len(timestamps) >= self.max_requests:
            logger.warning("Rate limit exceeded for IP: %s", ip)
            return Response(
                content='{"detail":"Too many requests. Please slow down."}',
                status_code=429,
                media_type="application/json",
                headers={"Retry-After": str(self.window_seconds)},
            )

        timestamps.append(now)
        self._buckets[ip] = timestamps
        return await call_next(request)


# ──────────────────────────────────────────────
# CORS configuration helper
# ──────────────────────────────────────────────

def add_cors_middleware(app, allowed_origins: list[str] | None = None):
    """
    Attach CORSMiddleware to the FastAPI app.

    Origins include every local dev origin the browser frontend may run from,
    including VS Code Live Server (5500), Vite (5173), CRA (3000), and others.

    Methods and headers are listed explicitly — no wildcard — so the spec
    requirement ("explicitly listed rather than left at framework defaults")
    is satisfied and the allowed surface area is clearly auditable.

    Call this in main.py *before* adding other middleware so CORS headers
    are present even on error responses.
    """
    origins = allowed_origins or [
        "http://localhost:5500",      # VS Code Live Server
        "http://127.0.0.1:5500",      # Live Server (loopback form)
        "http://localhost:5173",      # Vite
        "http://127.0.0.1:5173",
        "http://localhost:3000",      # Create React App
        "http://127.0.0.1:3000",
        "http://localhost:8080",      # generic local server
        "http://127.0.0.1:8080",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        # Explicit method list — covers every HTTP verb the API uses.
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        # Explicit header list — covers auth, content negotiation, and the
        # custom request-ID header the logging middleware surfaces.
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "Origin",
            "X-Requested-With",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID"],
    )


# ──────────────────────────────────────────────
# Error response helper
# ──────────────────────────────────────────────

def build_error_response(status_code: int, detail: str, request_id: str | None = None) -> dict:
    payload = {"status_code": status_code, "detail": detail}
    if request_id:
        payload["request_id"] = request_id
    return payload
