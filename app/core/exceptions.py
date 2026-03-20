"""Custom exceptions for the application."""

from fastapi import HTTPException, status


class PretoException(Exception):
    """Base exception for Preto API."""

    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        """Initialize exception."""
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class EmailVerificationRequired(HTTPException):
    """Exception raised when email verification is required (Gap #6)."""

    def __init__(
        self,
        detail: str = "Email verification required. Please verify your email to continue.",
    ):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
            headers={"X-Email-Verification-Required": "true"},
        )


class AccountLockedException(HTTPException):
    """Exception raised when account is locked due to failed login attempts (Gap #7)."""

    def __init__(self, locked_until: str):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account locked due to multiple failed login attempts. Try again after {locked_until}.",
            headers={"X-Account-Locked-Until": locked_until},
        )


class InvalidCredentialsException(HTTPException):
    """Exception raised for invalid credentials."""

    def __init__(self):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )


class WorkspaceNotFoundException(HTTPException):
    """Exception raised when workspace is not found."""

    def __init__(self, workspace_id: int | None = None):
        """Initialize exception."""
        detail = f"Workspace {workspace_id} not found" if workspace_id else "Workspace not found"
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
        )


class PermissionDeniedException(HTTPException):
    """Exception raised when user doesn't have permission."""

    def __init__(self, detail: str = "Permission denied"):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )


class ResourceNotFoundException(HTTPException):
    """Exception raised when resource is not found."""

    def __init__(self, resource: str, resource_id: int | str | None = None):
        """Initialize exception."""
        detail = (
            f"{resource} {resource_id} not found"
            if resource_id
            else f"{resource} not found"
        )
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
        )


class PlanLimitExceededException(HTTPException):
    """Exception raised when plan limit is exceeded."""

    def __init__(self, limit_name: str, limit_value: int | str):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=f"Plan limit exceeded: {limit_name} (limit: {limit_value}). Please upgrade your plan.",
            headers={"X-Plan-Limit-Exceeded": limit_name},
        )


class InvalidTokenException(HTTPException):
    """Exception raised for invalid or expired token."""

    def __init__(self, detail: str = "Invalid or expired token"):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
        )


class BillingError(HTTPException):
    """Exception raised for billing-related errors (e.g., checkout failure)."""

    def __init__(self, detail: str = "Billing error"):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=detail,
        )


class PaymentProviderError(HTTPException):
    """Exception raised when payment provider (Razorpay/Stripe) returns an error."""

    def __init__(self, detail: str = "Payment provider error"):
        """Initialize exception."""
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        )
