"""Authentication API endpoints with all gaps addressed."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.config import settings
from app.core.exceptions import AccountLockedException, InvalidCredentialsException
from app.core.redis import delete_cache, get_cache, set_cache
from app.core.security import create_access_token, create_refresh_token
from app.models.user import User
from app.repositories.member_repo import MemberRepository
from app.repositories.token_repo import TokenRepository
from app.repositories.user_repo import UserRepository
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    LogoutRequest,
    OAuthCallbackRequest,
    OAuthCallbackResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RefreshTokenRequest,
    RefreshTokenResponse,
    ResendVerificationRequest,
    SignupRequest,
    SignupResponse,
    UserProfile,
    VerificationResponse,
    VerifyEmailRequest,
)
from app.services.auth_service import AuthService
from app.services.email_service import EmailService
from app.services.oauth_service import OAuthService

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    data: SignupRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SignupResponse:
    """
    Sign up new user with auto-generated workspace and API key (Gap #11).

    Creates:
    - User account
    - Default workspace
    - Workspace membership (owner role)
    - Auto-generated API key (returned in response)

    Email verification link will be sent to user email.
    """
    auth_service = AuthService(db)
    email_service = EmailService()

    try:
        # Create user, workspace, and API key
        user, api_key = await auth_service.signup(
            email=data.email,
            password=data.password,
            name=data.name,
            workspace_name=data.workspace_name,
        )

        # Get workspace
        member_repo = MemberRepository(db)
        memberships = await member_repo.get_user_workspaces(user.id)
        workspace = memberships[0][1]  # First workspace

        # Generate tokens
        from app.core.security import create_access_token, create_refresh_token

        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})

        # Send verification email
        verification_url = (
            f"{settings.frontend_url}/verify-email?token={user.verification_token}"
        )
        await email_service.send_verification_email(
            to_email=user.email,
            name=user.name,
            verification_url=verification_url,
        )

        # Send welcome email
        try:
            await email_service.send_welcome_email(
                to_email=user.email,
                name=user.name,
                workspace_name=workspace.name,
            )
        except Exception:
            pass  # Don't fail signup if welcome email fails

        # New users always start with onboarding
        redirect_url = "/onboarding/connect"

        return SignupResponse(
            user_id=user.id,
            email=user.email,
            name=user.name,
            workspace_id=workspace.id,
            workspace_name=workspace.name,
            api_key=api_key,  # Gap #11: Auto-generated key
            access_token=access_token,
            refresh_token=refresh_token,
            redirect=redirect_url,
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/login", response_model=LoginResponse)
async def login(
    data: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LoginResponse:
    """
    Login with progressive lockout and remember me (Gaps #7, #8, #12).

    Progressive lockout:
    - 5 failed attempts → 5 minutes lockout
    - 10 failed attempts → 30 minutes lockout
    - 15+ failed attempts → 24 hours lockout

    Remember me:
    - false → 30 days refresh token
    - true → 90 days refresh token
    """
    auth_service = AuthService(db)

    try:
        access_token, refresh_token, user = await auth_service.login(
            email=data.email,
            password=data.password,
            remember_me=data.remember_me,  # Gap #8
        )

        # Get user's workspace
        member_repo = MemberRepository(db)
        memberships = await member_repo.get_user_workspaces(user.id)
        workspace = memberships[0][1] if memberships else None

        if not workspace:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="User has no workspace",
            )

        # Check onboarding status and determine redirect
        from app.services.onboarding_service import OnboardingService

        onboarding_service = OnboardingService(db)
        onboarding_status = await onboarding_service.get_onboarding_status(workspace.id)

        # Determine redirect URL based on onboarding completion
        redirect_url = data.redirect  # Use requested redirect if provided
        if not redirect_url:
            # Default redirect based on onboarding status
            redirect_url = "/dashboard" if onboarding_status["is_complete"] else "/onboarding/connect"

        return LoginResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            redirect=redirect_url,
            user_id=user.id,
            email=user.email,
            name=user.name,
            workspace_id=workspace.id,
            workspace_name=workspace.name,
        )

    except (InvalidCredentialsException, AccountLockedException) as e:
        raise e


@router.post("/refresh", response_model=RefreshTokenResponse)
async def refresh_token(
    data: RefreshTokenRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RefreshTokenResponse:
    """Refresh access token using refresh token."""
    auth_service = AuthService(db)

    try:
        access_token = await auth_service.refresh_access_token(data.refresh_token)

        return RefreshTokenResponse(access_token=access_token)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        )


@router.post("/verify-email", response_model=VerificationResponse)
async def verify_email(
    data: VerifyEmailRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> VerificationResponse:
    """Verify user email with verification token."""
    auth_service = AuthService(db)

    try:
        await auth_service.verify_email(data.token)

        return VerificationResponse(
            message="Email verified successfully",
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/resend-verification", response_model=VerificationResponse)
async def resend_verification_email(
    data: ResendVerificationRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> VerificationResponse:
    """
    Resend email verification email (Gap #6).

    This endpoint allows users who didn't receive or lost their verification email
    to request a new one.
    """
    auth_service = AuthService(db)
    email_service = EmailService()

    # Get user
    from app.repositories.user_repo import UserRepository

    user_repo = UserRepository(db)
    user = await user_repo.get_by_email(data.email)

    if not user:
        # Don't reveal if email exists
        return VerificationResponse(
            message="If the email exists, a verification email has been sent.",
        )

    try:
        # Generate new token
        verification_token = await auth_service.resend_verification_email(user)

        # Send email
        verification_url = (
            f"{settings.frontend_url}/verify-email?token={verification_token}"
        )
        await email_service.send_verification_email(
            to_email=user.email,
            name=user.name,
            verification_url=verification_url,
        )

        return VerificationResponse(
            message="Verification email sent successfully",
        )

    except ValueError:
        # Email already verified
        return VerificationResponse(
            message="Email is already verified",
        )


@router.post("/logout", response_model=VerificationResponse)
async def logout(
    data: LogoutRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> VerificationResponse:
    """
    Logout user by revoking refresh token.

    If all_devices=true, revokes all refresh tokens for the user.
    """
    auth_service = AuthService(db)

    if data.all_devices:
        await auth_service.logout_all_devices(current_user.id)
        message = "Logged out from all devices"
    elif data.refresh_token:
        await auth_service.logout(data.refresh_token)
        message = "Logged out successfully"
    else:
        message = "No action taken"

    return VerificationResponse(message=message)


@router.get("/me", response_model=UserProfile)
async def get_current_user_profile(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserProfile:
    """Get current authenticated user profile."""
    return UserProfile.model_validate(current_user)


# OAuth endpoints — Google and GitHub


@router.get("/oauth/google")
async def google_oauth_login(
    redirect: str = Query(..., description="Frontend callback URL"),
) -> RedirectResponse:
    """Initiate Google OAuth login — generates state token, redirects to Google."""
    if not settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Google OAuth is not configured",
        )

    state = secrets.token_urlsafe(32)
    redirect_uri = f"{redirect}?provider=google"

    await set_cache(
        f"oauth_state:{state}",
        {"provider": "google", "redirect_uri": redirect_uri},
        ttl=600,
    )

    auth_url = OAuthService.get_google_auth_url(redirect_uri=redirect_uri, state=state)
    return RedirectResponse(url=auth_url)


@router.post("/oauth/google/callback", response_model=OAuthCallbackResponse)
async def google_oauth_callback(
    data: OAuthCallbackRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OAuthCallbackResponse:
    """Handle Google OAuth callback — validates state, exchanges code, returns JWT tokens."""
    state_data = await get_cache(f"oauth_state:{data.state}")
    if not state_data or state_data.get("provider") != "google":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state",
        )
    await delete_cache(f"oauth_state:{data.state}")

    redirect_uri = state_data["redirect_uri"]

    try:
        user_info = await OAuthService.exchange_google_code(
            code=data.code,
            redirect_uri=redirect_uri,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to exchange Google code: {exc}",
        ) from exc

    if not user_info.get("email"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account has no email address",
        )

    oauth_service = OAuthService(db)
    user, workspace = await oauth_service.find_or_create_oauth_user(
        email=user_info["email"],
        name=user_info.get("name") or user_info["email"].split("@")[0],
        provider="google",
        provider_id=user_info["sub"],
        avatar_url=user_info.get("picture"),
    )

    access_token = create_access_token({"sub": str(user.id)})
    refresh_token_str = create_refresh_token({"sub": str(user.id)})

    from datetime import UTC, datetime, timedelta

    token_repo = TokenRepository(db)
    await token_repo.create(
        user_id=user.id,
        token=refresh_token_str,
        expires_at=datetime.now(UTC)
        + timedelta(days=settings.jwt_refresh_token_expire_days_short),
    )
    await db.commit()

    from app.services.onboarding_service import OnboardingService

    onboarding_service = OnboardingService(db)
    onboarding_status = await onboarding_service.get_onboarding_status(workspace.id)
    redirect_url = "/dashboard" if onboarding_status["is_complete"] else "/onboarding/connect"

    # Send welcome email for new OAuth users
    if not onboarding_status["is_complete"]:
        try:
            email_service = EmailService()
            await email_service.send_welcome_email(
                to_email=user.email,
                name=user.name,
                workspace_name=workspace.name,
            )
        except Exception:
            pass  # Don't fail OAuth flow if welcome email fails

    return OAuthCallbackResponse(
        access_token=access_token,
        refresh_token=refresh_token_str,
        user_id=user.id,
        email=user.email,
        name=user.name,
        workspace_id=workspace.id,
        workspace_name=workspace.name,
        redirect=redirect_url,
    )


@router.post("/password-reset", response_model=VerificationResponse)
async def request_password_reset(
    data: PasswordResetRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> VerificationResponse:
    """
    Request a password reset email.

    Always returns 200 regardless of whether the email exists (prevents enumeration).
    """
    user_repo = UserRepository(db)
    user = await user_repo.get_by_email(data.email)

    if user:
        token = secrets.token_urlsafe(32)
        expires = datetime.now(UTC) + timedelta(minutes=settings.password_reset_expire_minutes)
        await user_repo.set_reset_token(user, token, expires)
        await db.commit()

        reset_url = f"{settings.frontend_url}/reset-password?token={token}"
        try:
            email_service = EmailService()
            await email_service.send_password_reset_email(
                to_email=user.email,
                name=user.name,
                reset_url=reset_url,
            )
        except Exception as e:
            print(f"[EMAIL] Password reset email failed for {user.email}: {e}")

    return VerificationResponse(message="If that email is registered, a reset link has been sent.")


@router.post("/password-reset-confirm", response_model=VerificationResponse)
async def confirm_password_reset(
    data: PasswordResetConfirmRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> VerificationResponse:
    """Reset password using a valid reset token."""
    from app.core.security import hash_password

    user_repo = UserRepository(db)
    user = await user_repo.get_by_reset_token(data.token)

    if not user or not user.reset_token_expires:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token.",
        )

    if user.reset_token_expires < datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token has expired.",
        )

    user.password_hash = hash_password(data.new_password)
    await user_repo.set_reset_token(user, None, None)
    await db.commit()

    return VerificationResponse(message="Password has been reset successfully.")


@router.get("/oauth/github")
async def github_oauth_login(
    redirect: str = Query(..., description="Frontend callback URL"),
) -> RedirectResponse:
    """Initiate GitHub OAuth login — generates state token, redirects to GitHub."""
    if not settings.github_client_id:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="GitHub OAuth is not configured",
        )

    state = secrets.token_urlsafe(32)
    redirect_uri = f"{redirect}?provider=github"

    await set_cache(
        f"oauth_state:{state}",
        {"provider": "github", "redirect_uri": redirect_uri},
        ttl=600,
    )

    auth_url = OAuthService.get_github_auth_url(redirect_uri=redirect_uri, state=state)
    return RedirectResponse(url=auth_url)


@router.post("/oauth/github/callback", response_model=OAuthCallbackResponse)
async def github_oauth_callback(
    data: OAuthCallbackRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OAuthCallbackResponse:
    """Handle GitHub OAuth callback — validates state, exchanges code, returns JWT tokens."""
    state_data = await get_cache(f"oauth_state:{data.state}")
    if not state_data or state_data.get("provider") != "github":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state",
        )
    await delete_cache(f"oauth_state:{data.state}")

    redirect_uri = state_data["redirect_uri"]

    try:
        user_info = await OAuthService.exchange_github_code(
            code=data.code,
            redirect_uri=redirect_uri,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to exchange GitHub code: {exc}",
        ) from exc

    if not user_info.get("email"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GitHub account has no verified email address. Please add a public email to your GitHub profile.",
        )

    oauth_service = OAuthService(db)
    user, workspace = await oauth_service.find_or_create_oauth_user(
        email=user_info["email"],
        name=user_info.get("name") or user_info["email"].split("@")[0],
        provider="github",
        provider_id=user_info["sub"],
        avatar_url=user_info.get("picture"),
    )

    access_token = create_access_token({"sub": str(user.id)})
    refresh_token_str = create_refresh_token({"sub": str(user.id)})

    from datetime import UTC, datetime, timedelta

    token_repo = TokenRepository(db)
    await token_repo.create(
        user_id=user.id,
        token=refresh_token_str,
        expires_at=datetime.now(UTC)
        + timedelta(days=settings.jwt_refresh_token_expire_days_short),
    )
    await db.commit()

    from app.services.onboarding_service import OnboardingService

    onboarding_service = OnboardingService(db)
    onboarding_status = await onboarding_service.get_onboarding_status(workspace.id)
    redirect_url = "/dashboard" if onboarding_status["is_complete"] else "/onboarding/connect"

    # Send welcome email for new OAuth users
    if not onboarding_status["is_complete"]:
        try:
            email_service = EmailService()
            await email_service.send_welcome_email(
                to_email=user.email,
                name=user.name,
                workspace_name=workspace.name,
            )
        except Exception:
            pass  # Don't fail OAuth flow if welcome email fails

    return OAuthCallbackResponse(
        access_token=access_token,
        refresh_token=refresh_token_str,
        user_id=user.id,
        email=user.email,
        name=user.name,
        workspace_id=workspace.id,
        workspace_name=workspace.name,
        redirect=redirect_url,
    )
