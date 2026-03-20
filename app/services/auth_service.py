"""
Authentication service with progressive lockout, remember me, and auto-key generation.

Gaps addressed:
- #7: Progressive account lockout (5min/30min/24h)
- #8: Remember me functionality
- #11: Auto-generated API key on signup
"""

from datetime import UTC, datetime, timedelta

from slugify import slugify
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.constants import PlanTier, WorkspaceRole
from app.core.exceptions import AccountLockedException, InvalidCredentialsException
from app.core.security import (
    create_access_token,
    create_refresh_token,
    generate_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.repositories.key_repo import KeyRepository
from app.repositories.member_repo import MemberRepository
from app.repositories.token_repo import TokenRepository
from app.repositories.user_repo import UserRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.services.key_service import KeyService


class AuthService:
    """Service for authentication operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.user_repo = UserRepository(db)
        self.workspace_repo = WorkspaceRepository(db)
        self.member_repo = MemberRepository(db)
        self.token_repo = TokenRepository(db)
        self.key_repo = KeyRepository(db)
        self.key_service = KeyService(db)

    async def signup(
        self,
        email: str,
        password: str,
        name: str,
        workspace_name: str | None = None,
    ) -> tuple[User, str]:
        """
        Sign up new user with auto-generated workspace and API key (Gap #11).

        Args:
            email: User email
            password: User password
            name: User name
            workspace_name: Optional workspace name (defaults to user's name)

        Returns:
            Tuple of (user, api_key)

        Raises:
            ValueError: If email already exists
        """
        # Check if email exists
        existing_user = await self.user_repo.get_by_email(email)
        if existing_user:
            raise ValueError("Email already registered")

        # Generate verification token
        verification_token = generate_token()

        # Create user
        user = await self.user_repo.create(
            email=email.lower(),
            password_hash=hash_password(password),
            name=name,
            email_verified=False,
            verification_token=verification_token,
        )

        # Create workspace
        workspace_name = workspace_name or f"{name}'s Workspace"
        slug = slugify(workspace_name)

        # Ensure slug is unique
        counter = 1
        original_slug = slug
        while await self.workspace_repo.get_by_slug(slug):
            slug = f"{original_slug}-{counter}"
            counter += 1

        workspace = await self.workspace_repo.create(
            name=workspace_name,
            slug=slug,
            plan=PlanTier.FREE.value,
        )

        # Add user as owner
        await self.member_repo.create(
            workspace_id=workspace.id,
            user_id=user.id,
            role=WorkspaceRole.OWNER.value,
        )

        # Auto-generate API key (Gap #11)
        api_key = await self.key_service.create_key(
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name="Default API Key",
            description="Auto-generated on signup",
        )

        # Commit transaction
        await self.db.commit()

        return user, api_key

    async def login(
        self,
        email: str,
        password: str,
        remember_me: bool = False,
    ) -> tuple[str, str, User]:
        """
        Login user with progressive lockout and remember me (Gaps #7, #8).

        Progressive lockout:
        - 5 failed attempts → 5 minutes lockout
        - 10 failed attempts → 30 minutes lockout
        - 15+ failed attempts → 24 hours lockout

        Args:
            email: User email
            password: User password
            remember_me: If True, refresh token expires in 90 days vs 30 days

        Returns:
            Tuple of (access_token, refresh_token, user)

        Raises:
            AccountLockedException: If account is locked (Gap #7)
            InvalidCredentialsException: If credentials are invalid
        """
        # Get user
        user = await self.user_repo.get_by_email(email)
        if not user or not user.password_hash:
            # Don't reveal if email exists
            raise InvalidCredentialsException()

        # Check if account is locked (Gap #7)
        locked_until = user.locked_until
        if locked_until and locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=UTC)
        if locked_until and locked_until > datetime.now(UTC):
            raise AccountLockedException(
                locked_until=user.locked_until.isoformat()
            )

        # Verify password
        if not verify_password(password, user.password_hash):
            # Increment failed login attempts and apply progressive lockout
            await self._handle_failed_login(user)
            raise InvalidCredentialsException()

        # Check if user is active
        if not user.is_active:
            raise InvalidCredentialsException()

        # Reset failed login attempts
        await self.user_repo.reset_failed_login(user)
        await self.user_repo.update_last_login(user)

        # Generate tokens
        access_token = create_access_token({"sub": str(user.id)})
        refresh_token_str = create_refresh_token(
            {"sub": str(user.id)},
            remember_me=remember_me,  # Gap #8
        )

        # Store refresh token
        expires_days = (
            settings.jwt_refresh_token_expire_days_long
            if remember_me
            else settings.jwt_refresh_token_expire_days_short
        )

        await self.token_repo.create(
            user_id=user.id,
            token=refresh_token_str,
            expires_at=datetime.now(UTC) + timedelta(days=expires_days),
            remember_me=remember_me,  # Gap #8
        )

        await self.db.commit()

        return access_token, refresh_token_str, user

    async def _handle_failed_login(self, user: User) -> None:
        """
        Handle failed login with progressive lockout (Gap #7).

        Lockout policy:
        - 5 attempts: 5 minutes
        - 10 attempts: 30 minutes
        - 15+ attempts: 24 hours
        """
        # Increment failed attempts
        user = await self.user_repo.increment_failed_login(user)

        # Apply progressive lockout
        if user.failed_login_attempts >= settings.lockout_threshold_third:
            # 15+ attempts → 24 hours
            locked_until = datetime.now(UTC) + timedelta(
                hours=settings.lockout_duration_third_hours
            )
            await self.user_repo.lock_account(user, locked_until)

        elif user.failed_login_attempts >= settings.lockout_threshold_second:
            # 10 attempts → 30 minutes
            locked_until = datetime.now(UTC) + timedelta(
                minutes=settings.lockout_duration_second_minutes
            )
            await self.user_repo.lock_account(user, locked_until)

        elif user.failed_login_attempts >= settings.lockout_threshold_first:
            # 5 attempts → 5 minutes
            locked_until = datetime.now(UTC) + timedelta(
                minutes=settings.lockout_duration_first_minutes
            )
            await self.user_repo.lock_account(user, locked_until)

        await self.db.commit()

    async def refresh_access_token(self, refresh_token: str) -> str:
        """
        Refresh access token using refresh token.

        Args:
            refresh_token: Refresh token

        Returns:
            New access token

        Raises:
            ValueError: If refresh token is invalid or expired
        """
        # Get refresh token from database
        token = await self.token_repo.get_by_token(refresh_token)

        if not token or token.is_revoked:
            raise ValueError("Invalid refresh token")

        expires_at = token.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at < datetime.now(UTC):
            raise ValueError("Refresh token expired")

        # Update last used
        await self.token_repo.update_last_used(token)

        # Generate new access token
        access_token = create_access_token({"sub": str(token.user_id)})

        await self.db.commit()

        return access_token

    async def verify_email(self, token: str) -> User:
        """
        Verify user email with token.

        Args:
            token: Verification token

        Returns:
            Verified user

        Raises:
            ValueError: If token is invalid
        """
        # Find user by verification token
        result = await self.db.execute(
            self.db.query(User).where(User.verification_token == token)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise ValueError("Invalid verification token")

        # Mark as verified
        user = await self.user_repo.verify_email(user)

        await self.db.commit()

        return user

    async def resend_verification_email(self, user: User) -> str:
        """
        Resend verification email (Gap #6).

        Args:
            user: User to resend verification to

        Returns:
            New verification token

        Raises:
            ValueError: If email already verified
        """
        if user.email_verified:
            raise ValueError("Email already verified")

        # Generate new verification token
        verification_token = generate_token()

        await self.user_repo.update(user, verification_token=verification_token)
        await self.db.commit()

        return verification_token

    async def logout(self, refresh_token: str) -> None:
        """
        Logout user by revoking refresh token.

        Args:
            refresh_token: Refresh token to revoke
        """
        token = await self.token_repo.get_by_token(refresh_token)
        if token:
            await self.token_repo.revoke(token)
            await self.db.commit()

    async def logout_all_devices(self, user_id: int) -> None:
        """
        Logout user from all devices by revoking all refresh tokens.

        Args:
            user_id: User ID
        """
        await self.token_repo.revoke_all_user_tokens(user_id)
        await self.db.commit()
