"""Common schemas used across the API."""

from datetime import date, datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field, field_validator

T = TypeVar("T")


class PaginationParams(BaseModel):
    """Pagination query parameters."""

    page: int = Field(default=1, ge=1, description="Page number (1-indexed)")
    page_size: int = Field(default=20, ge=1, le=100, description="Items per page")

    @property
    def offset(self) -> int:
        """Calculate offset for database query."""
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        """Get limit (alias for page_size)."""
        return self.page_size


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response."""

    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int

    @staticmethod
    def create(
        items: list[T],
        total: int,
        page: int,
        page_size: int,
    ) -> "PaginatedResponse[T]":
        """Create paginated response with calculated total pages."""
        total_pages = (total + page_size - 1) // page_size
        return PaginatedResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )


class DateRangeParams(BaseModel):
    """Date range query parameters."""

    start_date: date | None = Field(
        default=None,
        description="Start date (inclusive)",
    )
    end_date: date | None = Field(
        default=None,
        description="End date (inclusive)",
    )

    @field_validator("end_date")
    @classmethod
    def validate_date_range(cls, v: date | None, info: Any) -> date | None:
        """Ensure end_date is after start_date."""
        if v and info.data.get("start_date"):
            if v < info.data["start_date"]:
                raise ValueError("end_date must be after or equal to start_date")
        return v


class ErrorResponse(BaseModel):
    """Standard error response."""

    error: str
    message: str
    details: dict[str, Any] | None = None


class SuccessResponse(BaseModel):
    """Standard success response."""

    success: bool = True
    message: str


class HealthCheckResponse(BaseModel):
    """Health check response."""

    status: str
    timestamp: datetime
    services: dict[str, dict[str, Any]]
