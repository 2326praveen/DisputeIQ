"""Access code gate and in-memory rate limiter to protect live demo API credits."""

from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request

from app.config import get_settings


class SlidingWindowRateLimiter:
    """Thread/async-safe single-process sliding-window rate limiter by client key."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit_per_minute: int) -> None:
        """Raise 429 if key exceeded limit_per_minute within the last 60 seconds."""
        if limit_per_minute <= 0:
            return
        now = time.monotonic()
        cutoff = now - 60.0
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit_per_minute:
            retry_after = max(1, int(60.0 - (now - bucket[0])))
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded for live demo endpoints. Please wait a minute.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)

    def reset(self) -> None:
        """Clear rate-limit counters (useful in tests)."""
        self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


async def require_demo_access(
    request: Request,
    x_access_code: str | None = Header(default=None, alias="X-Access-Code"),
) -> None:
    """Enforce DEMO_ACCESS_CODE and per-minute rate limit on credit-consuming routes."""
    settings = get_settings()
    expected = (settings.demo_access_code or "").strip()
    if expected:
        provided = (x_access_code or "").strip()
        if not provided or not hmac.compare_digest(provided, expected):
            raise HTTPException(
                status_code=401,
                detail="Invalid or missing X-Access-Code header.",
            )

    client_host = request.client.host if request.client else "unknown"
    rate_limiter.check(client_host, settings.rate_limit_per_minute)
