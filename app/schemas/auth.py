"""Authentication request/response schemas."""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

# Signup


class SignupRequest(BaseModel):
    """Signup request."""

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=100)
    name: str = Field(..., min_length=1, max_length=255)
    workspace_name: str | None = Field(None, max_length=255)


class SignupResponse(BaseModel):
    """Signup response with auto-generated API key (Gap #11)."""

    user_id: int
    email: str
    name: str
    workspace_id: int
    workspace_name: str
    api_key: str  # Gap #11: Return auto-generated key
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    redirect: str | None = None  # Redirect URL based on onboarding status

    class Config:
        """Pydantic config."""

        from_attributes = True


# Login


class LoginRequest(BaseModel):
    """Login request with remember me (Gap #8)."""

    email: EmailStr
    password: str
    remember_me: bool = False  # Gap #8
    redirect: str | None = None  # Gap #12: Deep link redirect


class LoginResponse(BaseModel):
    """Login response with user data."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    redirect: str | None = None  # Gap #12: Return redirect URL if provided
    user_id: int
    email: str
    name: str
    workspace_id: int
    workspace_name: str

    class Config:
        """Pydantic config."""

        from_attributes = True


# Refresh Token


class RefreshTokenRequest(BaseModel):
    """Refresh token request."""

    refresh_token: str


class RefreshTokenResponse(BaseModel):
    """Refresh token response."""

    access_token: str
    token_type: str = "bearer"


# Email Verification


class VerifyEmailRequest(BaseModel):
    """Email verification request."""

    token: str


class ResendVerificationRequest(BaseModel):
    """Resend verification email request (Gap #6)."""

    email: EmailStr


class VerificationResponse(BaseModel):
    """Verification response."""

    success: bool = True
    message: str


# Password Reset


class PasswordResetRequest(BaseModel):
    """Password reset request."""

    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    """Password reset confirmation."""

    token: str
    new_password: str = Field(..., min_length=8, max_length=100)


# OAuth


class OAuthCallbackRequest(BaseModel):
    """OAuth callback request with code and state."""

    code: str
    state: str


class OAuthCallbackResponse(BaseModel):
    """OAuth callback response — flat shape matching LoginResponse."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: int
    email: str
    name: str
    workspace_id: int
    workspace_name: str
    redirect: str | None = None


# User Profile


class UserProfile(BaseModel):
    """User profile response."""

    id: int
    email: str
    name: str
    avatar_url: str | None
    email_verified: bool
    email_verified_at: datetime | None
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None

    class Config:
        """Pydantic config."""

        from_attributes = True


# Logout


class LogoutRequest(BaseModel):
    """Logout request."""

    refresh_token: str | None = None
    all_devices: bool = False
