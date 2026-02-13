"""Refresh token repository for data access."""

from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.refresh_token import RefreshToken


class TokenRepository:
    """Repository for RefreshToken model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_by_token(self, token: str) -> RefreshToken | None:
        """Get refresh token by token string."""
        result = await self.db.execute(
            select(RefreshToken).where(RefreshToken.token == token)
        )
        return result.scalar_one_or_none()

    async def get_user_tokens(self, user_id: int) -> list[RefreshToken]:
        """Get all refresh tokens for user."""
        result = await self.db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.is_revoked == False,  # noqa: E712
            )
            .order_by(RefreshToken.created_at.desc())
        )
        return list(result.scalars().all())

    async def create(self, **kwargs) -> RefreshToken:
        """Create new refresh token."""
        token = RefreshToken(**kwargs)
        self.db.add(token)
        await self.db.flush()
        await self.db.refresh(token)
        return token

    async def update_last_used(self, token: RefreshToken) -> RefreshToken:
        """Update last used timestamp."""
        token.last_used_at = datetime.now(timezone.utc)

        await self.db.flush()
        await self.db.refresh(token)
        return token

    async def revoke(self, token: RefreshToken) -> RefreshToken:
        """Revoke refresh token."""
        token.is_revoked = True

        await self.db.flush()
        await self.db.refresh(token)
        return token

    async def revoke_all_user_tokens(self, user_id: int) -> None:
        """Revoke all refresh tokens for user."""
        await self.db.execute(
            delete(RefreshToken).where(RefreshToken.user_id == user_id)
        )
        await self.db.flush()

    async def delete_expired(self) -> int:
        """Delete expired refresh tokens."""
        result = await self.db.execute(
            delete(RefreshToken).where(
                RefreshToken.expires_at < datetime.now(timezone.utc)
            )
        )
        await self.db.flush()
        return result.rowcount or 0
