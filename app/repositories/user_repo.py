"""User repository for data access."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    """Repository for User model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_by_id(self, user_id: int) -> User | None:
        """Get user by ID."""
        result = await self.db.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        """Get user by email."""
        result = await self.db.execute(
            select(User).where(User.email == email.lower())
        )
        return result.scalar_one_or_none()

    async def get_by_oauth_provider(
        self,
        provider: str,
        provider_id: str,
    ) -> User | None:
        """Get user by OAuth provider and ID."""
        result = await self.db.execute(
            select(User).where(
                User.oauth_provider == provider,
                User.oauth_provider_id == provider_id,
            )
        )
        return result.scalar_one_or_none()

    async def create(self, **kwargs) -> User:
        """Create new user."""
        # Normalize email
        if "email" in kwargs:
            kwargs["email"] = kwargs["email"].lower()

        user = User(**kwargs)
        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def update(self, user: User, **kwargs) -> User:
        """Update user."""
        for key, value in kwargs.items():
            if key == "email":
                value = value.lower()
            setattr(user, key, value)

        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def verify_email(self, user: User) -> User:
        """Mark user email as verified."""
        user.email_verified = True
        user.email_verified_at = datetime.now(UTC)
        user.verification_token = None

        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def increment_failed_login(self, user: User) -> User:
        """Increment failed login attempts."""
        user.failed_login_attempts += 1
        user.last_failed_login = datetime.now(UTC)

        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def reset_failed_login(self, user: User) -> User:
        """Reset failed login attempts."""
        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_failed_login = None

        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def lock_account(self, user: User, locked_until: datetime) -> User:
        """Lock user account until specified time."""
        user.locked_until = locked_until

        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def update_last_login(self, user: User) -> User:
        """Update last login timestamp."""
        user.last_login_at = datetime.now(UTC)

        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def get_by_reset_token(self, token: str) -> User | None:
        """Get user by password reset token."""
        result = await self.db.execute(
            select(User).where(User.reset_token == token)
        )
        return result.scalar_one_or_none()

    async def set_reset_token(
        self, user: User, token: str | None, expires: "datetime | None"
    ) -> User:
        """Set or clear password reset token."""
        user.reset_token = token
        user.reset_token_expires = expires
        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def delete(self, user: User) -> None:
        """Delete user."""
        await self.db.delete(user)
        await self.db.flush()
