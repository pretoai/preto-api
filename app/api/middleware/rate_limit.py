"""Rate limiting middleware."""

import time
from collections.abc import Callable

from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.core.redis import get_redis


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware for rate limiting requests."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        """
        Rate limit requests based on IP address.

        Args:
            request: Incoming HTTP request
            call_next: Next middleware/handler

        Returns:
            HTTP response or 429 if rate limited
        """
        # Skip rate limiting for health check and docs
        if request.url.path in ["/health", "/api/v1/health", "/docs", "/redoc", "/openapi.json"]:
            return await call_next(request)

        # Get client IP
        client_ip = request.client.host if request.client else "unknown"

        # Rate limit key
        rate_limit_key = f"rate_limit:{client_ip}:{int(time.time() / 60)}"

        try:
            redis = await get_redis()

            # Increment counter
            current = await redis.incr(rate_limit_key)

            # Set expiry on first request
            if current == 1:
                await redis.expire(rate_limit_key, 60)

            # Check if rate limit exceeded
            if current > settings.rate_limit_per_minute:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": "rate_limit_exceeded",
                        "message": f"Rate limit exceeded. Maximum {settings.rate_limit_per_minute} requests per minute.",
                    },
                    headers={
                        "X-RateLimit-Limit": str(settings.rate_limit_per_minute),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(int(time.time() / 60 + 1) * 60),
                    },
                )

            # Process request
            response = await call_next(request)

            # Add rate limit headers
            response.headers["X-RateLimit-Limit"] = str(settings.rate_limit_per_minute)
            response.headers["X-RateLimit-Remaining"] = str(
                max(0, settings.rate_limit_per_minute - current)
            )
            response.headers["X-RateLimit-Reset"] = str(int(time.time() / 60 + 1) * 60)

            return response

        except Exception:
            # If Redis fails, allow request through (fail open)
            return await call_next(request)
