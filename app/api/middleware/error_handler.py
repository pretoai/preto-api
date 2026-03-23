"""Global error handling middleware."""

import traceback
from collections.abc import Callable

import sentry_sdk
from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings


class ErrorHandlerMiddleware(BaseHTTPMiddleware):
    """Middleware for global error handling."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> JSONResponse:
        """
        Handle all unhandled exceptions.

        Args:
            request: Incoming HTTP request
            call_next: Next middleware/handler

        Returns:
            HTTP response (error or success)
        """
        try:
            response = await call_next(request)
            return response
        except Exception as exc:
            sentry_sdk.capture_exception(exc)
            request_id = getattr(request.state, "request_id", "unknown")
            print(f"[ERROR] Request {request_id}: {str(exc)}")

            if settings.debug:
                print(traceback.format_exc())

            # Return generic error response
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "error": "internal_server_error",
                    "message": "An internal server error occurred. Please try again later.",
                    "request_id": request_id,
                    "detail": str(exc) if settings.debug else None,
                },
                headers={"X-Request-ID": request_id},
            )
