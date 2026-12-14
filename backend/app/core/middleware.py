"""Request context, security headers, body-size cap, rate limiting, access logs, metrics."""
import logging
import re
import threading
import time
import uuid
from collections import defaultdict, deque

from prometheus_client import CollectorRegistry, Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.logging_config import request_id_var

log = logging.getLogger("app.access")
_RID = re.compile(r"^[A-Za-z0-9\-]{8,64}$")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}


def client_ip(request: Request, trust_forwarded_for: bool = False) -> str:
    """Real client IP. X-Forwarded-For is honoured only when explicitly trusted (Vercel overwrites it)."""
    if trust_forwarded_for:
        fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or request.headers.get("x-real-ip", "").strip()
        if fwd:
            return fwd[:64]
    return request.client.host if request.client else "unknown"


class SlidingWindowLimiter:
    """Per-key sliding window. In-process: for several replicas use a shared store (Redis)."""

    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self._hits) > 10_000:  # bound memory
                for k in [k for k, v in self._hits.items() if not v][:1000]:
                    self._hits.pop(k, None)
            return True


class Metrics:
    def __init__(self):
        self.registry = CollectorRegistry()
        self.requests = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"], registry=self.registry)
        self.latency = Histogram("http_request_seconds", "Request latency", ["route"], registry=self.registry)


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, settings, limiter: SlidingWindowLimiter, metrics: Metrics):
        super().__init__(app)
        self.s, self.limiter, self.metrics = settings, limiter, metrics

    async def dispatch(self, request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if _RID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        ip = client_ip(request, self.s.trust_forwarded_for)
        try:
            response = await self._guarded(request, call_next, ip)
            for k, v in SECURITY_HEADERS.items():
                response.headers.setdefault(k, v)
            if self.s.is_production:
                response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            response.headers["X-Request-ID"] = rid
            route = getattr(request.scope.get("route"), "path", "unmatched")
            dur = time.perf_counter() - start
            self.metrics.requests.labels(request.method, route, str(response.status_code)).inc()
            self.metrics.latency.labels(route).observe(dur)
            log.info("request", extra={"method": request.method, "path": route, "status": response.status_code,
                                       "duration_ms": round(dur * 1000, 1), "event": "http"})
            return response
        finally:
            request_id_var.reset(token)

    async def _guarded(self, request: Request, call_next, ip: str):
        def reject(status, code, msg):
            return JSONResponse({"error": {"code": code, "message": msg, "request_id": request_id_var.get()}},
                                status_code=status)

        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > self.s.max_body_bytes:
            return reject(413, "payload_too_large", "Request body too large")
        path = request.url.path
        if path.endswith("/auth/login"):
            if not self.limiter.allow(f"login:{ip}", self.s.login_rate_limit_per_minute):
                return reject(429, "rate_limited", "Too many login attempts; try again later")
        if not path.startswith("/health") and not self.limiter.allow(f"api:{ip}", self.s.rate_limit_per_minute):
            return reject(429, "rate_limited", "Too many requests")
        return await call_next(request)
