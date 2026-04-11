"""FastAPI dependencies for authentication and authorization."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.database import get_db
from app.core.exceptions import EmailVerificationRequired, InvalidTokenException
from app.core.security import decode_token
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember

# HTTP Bearer token scheme
security = HTTPBearer()


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """
    Get current authenticated user with email verification check (Gap #6).

    After 72 hours of account creation, email verification is enforced.

    Args:
        credentials: HTTP Bearer token
        db: Database session

    Returns:
        Current user

    Raises:
        HTTPException: If token is invalid or user not found
        EmailVerificationRequired: If email verification required (Gap #6)
    """
    try:
        # Decode JWT token
        payload = decode_token(credentials.credentials)
        user_id: int | None = payload.get("sub")

        if user_id is None:
            raise InvalidTokenException("Invalid token payload")

    except JWTError as e:
        raise InvalidTokenException(f"Invalid token: {str(e)}")

    # Get user from database
    result = await db.execute(select(User).where(User.id == int(user_id)))
    user = result.scalar_one_or_none()

    if user is None:
        raise InvalidTokenException("User not found")

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )

    # Email Verification Enforcement (Gap #6)
    # After 72 hours, users must verify their email
    if settings.email_verification_required and not user.email_verified:
        grace_period_hours = settings.email_verification_grace_period_hours
        # Ensure created_at is timezone-aware (SQLite returns naive datetimes)
        created_at = user.created_at if user.created_at.tzinfo else user.created_at.replace(tzinfo=UTC)
        hours_since_creation = (
            datetime.now(UTC) - created_at
        ).total_seconds() / 3600

        if hours_since_creation > grace_period_hours:
            raise EmailVerificationRequired(
                detail=f"Email verification required. You have {grace_period_hours} hours from account creation to verify your email."
            )

    return user


async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """
    Get current active user.

    Args:
        current_user: Current user from token

    Returns:
        Current user if active

    Raises:
        HTTPException: If user is inactive
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user",
        )
    return current_user


async def get_current_superuser(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """
    Get current superuser.

    Args:
        current_user: Current user from token

    Returns:
        Current user if superuser

    Raises:
        HTTPException: If user is not superuser
    """
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Superuser privileges required",
        )
    return current_user


async def get_current_workspace(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-Id")] = None,
) -> Workspace:
    """
    Get current workspace with X-Workspace-Id header support (Gap #14).

    Priority:
    1. X-Workspace-Id header (if provided)
    2. User's first workspace (fallback)

    Args:
        current_user: Current authenticated user
        db: Database session
        x_workspace_id: Optional workspace ID from header (Gap #14)

    Returns:
        Workspace

    Raises:
        HTTPException: If workspace not found or user not a member
    """
    # Build query to get workspace membership
    query = (
        select(Workspace, WorkspaceMember)
        .join(WorkspaceMember, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == current_user.id)
    )

    # If X-Workspace-Id header provided, use it (Gap #14)
    if x_workspace_id:
        try:
            workspace_id = int(x_workspace_id)
            query = query.where(Workspace.id == workspace_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid X-Workspace-Id header",
            )

    # Execute query
    result = await db.execute(query)
    row = result.first()

    if row is None:
        if x_workspace_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not a member of workspace {x_workspace_id}",
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No workspace found. Please create a workspace first.",
            )

    workspace, member = row
    return workspace


async def get_current_member(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-Id")] = None,
) -> WorkspaceMember:
    """
    Get current workspace member.

    Args:
        current_user: Current authenticated user
        db: Database session
        x_workspace_id: Optional workspace ID from header

    Returns:
        WorkspaceMember

    Raises:
        HTTPException: If not a member of workspace
    """
    # Build query to get workspace membership
    query = (
        select(WorkspaceMember)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == current_user.id)
    )

    # If X-Workspace-Id header provided, use it
    if x_workspace_id:
        try:
            workspace_id = int(x_workspace_id)
            query = query.where(Workspace.id == workspace_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid X-Workspace-Id header",
            )

    # Execute query
    result = await db.execute(query)
    member = result.scalar_one_or_none()

    if member is None:
        if x_workspace_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not a member of workspace {x_workspace_id}",
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No workspace found. Please create a workspace first.",
            )

    return member


async def get_daemon_workspace(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Workspace:
    """Authenticate the preto daemon using a pk_live_* API key.

    The daemon sends its API key as: Authorization: Bearer pk_live_abc123...
    We distinguish daemon keys from JWT tokens by the 'pk_live_' prefix, then
    perform a SHA-256 hash lookup against preto_api_keys — the same mechanism
    the proxy uses via X-Preto-Key.

    Args:
        credentials: HTTP Bearer token (must start with 'pk_live_')
        db: Database session

    Returns:
        Workspace associated with the API key

    Raises:
        HTTPException 401: If key is missing, malformed, or not found
        HTTPException 403: If the key is revoked or workspace inactive
    """
    from app.core.security import hash_api_key
    from app.models.preto_api_key import PretoAPIKey

    token = credentials.credentials

    # Daemon API keys always begin with 'pk_live_' or 'pk_test_'
    if not (token.startswith("pk_live_") or token.startswith("pk_test_")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid daemon API key format",
        )

    key_hash = hash_api_key(token)
    result = await db.execute(
        select(PretoAPIKey).where(PretoAPIKey.key_hash == key_hash)
    )
    api_key = result.scalar_one_or_none()

    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key not found",
        )

    if not api_key.is_active or api_key.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API key has been revoked",
        )

    workspace_result = await db.execute(
        select(Workspace).where(Workspace.id == api_key.workspace_id)
    )
    workspace = workspace_result.scalar_one_or_none()

    if workspace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    return workspace


async def get_optional_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User | None:
    """
    Get current user if authenticated, None otherwise (for optional auth).

    Args:
        credentials: HTTP Bearer token (optional)
        db: Database session

    Returns:
        Current user or None
    """
    if credentials is None:
        return None

    try:
        return await get_current_user(credentials, db)
    except HTTPException:
        return None
