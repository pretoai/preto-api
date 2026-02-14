"""Authentication API endpoints with all gaps addressed."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.config import settings
from app.core.exceptions import AccountLockedException, InvalidCredentialsException
from app.models.user import User
from app.models.workspace_member import WorkspaceMember
from app.repositories.member_repo import MemberRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    LogoutRequest,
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


# OAuth endpoints (Google, GitHub) - Placeholders for now
# Will be fully implemented when OAuth integration is set up


@router.get("/oauth/google")
async def google_oauth_login() -> dict:
    """Initiate Google OAuth login."""
    # Placeholder - will redirect to Google OAuth
    return {
        "message": "Google OAuth not yet configured",
        "redirect_url": settings.google_redirect_uri,
    }


@router.get("/oauth/google/callback")
async def google_oauth_callback() -> dict:
    """Handle Google OAuth callback."""
    # Placeholder - will handle OAuth callback
    return {"message": "Google OAuth callback - not yet implemented"}


@router.get("/oauth/github")
async def github_oauth_login() -> dict:
    """Initiate GitHub OAuth login."""
    # Placeholder - will redirect to GitHub OAuth
    return {
        "message": "GitHub OAuth not yet configured",
        "redirect_url": settings.github_redirect_uri,
    }


@router.get("/oauth/github/callback")
async def github_oauth_callback() -> dict:
    """Handle GitHub OAuth callback."""
    # Placeholder - will handle OAuth callback
    return {"message": "GitHub OAuth callback - not yet implemented"}
