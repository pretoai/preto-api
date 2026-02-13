"""API key repository for data access (Gap #11)."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.preto_api_key import PretoAPIKey
from app.models.stored_provider_key import StoredProviderKey


class KeyRepository:
    """Repository for PretoAPIKey model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_by_id(self, key_id: int) -> PretoAPIKey | None:
        """Get API key by ID."""
        result = await self.db.execute(
            select(PretoAPIKey).where(PretoAPIKey.id == key_id)
        )
        return result.scalar_one_or_none()

    async def get_by_prefix(self, prefix: str) -> list[PretoAPIKey]:
        """Get API keys by prefix."""
        result = await self.db.execute(
            select(PretoAPIKey).where(PretoAPIKey.key_prefix == prefix)
        )
        return list(result.scalars().all())

    async def get_by_hash(self, key_hash: str) -> PretoAPIKey | None:
        """Get API key by hash."""
        result = await self.db.execute(
            select(PretoAPIKey).where(PretoAPIKey.key_hash == key_hash)
        )
        return result.scalar_one_or_none()

    async def get_workspace_keys(
        self,
        workspace_id: int,
        include_revoked: bool = False,
    ) -> list[PretoAPIKey]:
        """Get all API keys for workspace."""
        query = select(PretoAPIKey).where(PretoAPIKey.workspace_id == workspace_id)

        if not include_revoked:
            query = query.where(PretoAPIKey.is_active == True)  # noqa: E712

        result = await self.db.execute(query.order_by(PretoAPIKey.created_at.desc()))
        return list(result.scalars().all())

    async def count_workspace_keys(
        self,
        workspace_id: int,
        active_only: bool = True,
    ) -> int:
        """Count API keys for workspace."""
        query = select(PretoAPIKey).where(PretoAPIKey.workspace_id == workspace_id)

        if active_only:
            query = query.where(PretoAPIKey.is_active == True)  # noqa: E712

        result = await self.db.execute(query)
        return len(result.all())

    async def create(self, **kwargs) -> PretoAPIKey:
        """Create new API key."""
        key = PretoAPIKey(**kwargs)
        self.db.add(key)
        await self.db.flush()
        await self.db.refresh(key)
        return key

    async def update(self, key: PretoAPIKey, **kwargs) -> PretoAPIKey:
        """Update API key."""
        for attr, value in kwargs.items():
            setattr(key, attr, value)

        await self.db.flush()
        await self.db.refresh(key)
        return key

    async def update_last_used(self, key: PretoAPIKey) -> PretoAPIKey:
        """Update last used timestamp."""
        key.last_used_at = datetime.now(timezone.utc)

        await self.db.flush()
        await self.db.refresh(key)
        return key

    async def revoke(
        self,
        key: PretoAPIKey,
        revoked_by_user_id: int,
    ) -> PretoAPIKey:
        """Revoke API key."""
        key.is_active = False
        key.revoked_at = datetime.now(timezone.utc)
        key.revoked_by_user_id = revoked_by_user_id

        await self.db.flush()
        await self.db.refresh(key)
        return key

    async def delete(self, key: PretoAPIKey) -> None:
        """Delete API key."""
        await self.db.delete(key)
        await self.db.flush()

    # Provider Keys

    async def get_provider_key_by_id(
        self,
        provider_key_id: int,
    ) -> StoredProviderKey | None:
        """Get provider key by ID."""
        result = await self.db.execute(
            select(StoredProviderKey).where(StoredProviderKey.id == provider_key_id)
        )
        return result.scalar_one_or_none()

    async def get_workspace_provider_keys(
        self,
        workspace_id: int,
        provider: str | None = None,
        active_only: bool = True,
    ) -> list[StoredProviderKey]:
        """Get provider keys for workspace."""
        query = select(StoredProviderKey).where(
            StoredProviderKey.workspace_id == workspace_id
        )

        if provider:
            query = query.where(StoredProviderKey.provider == provider)

        if active_only:
            query = query.where(StoredProviderKey.is_active == True)  # noqa: E712

        result = await self.db.execute(query.order_by(StoredProviderKey.created_at.desc()))
        return list(result.scalars().all())

    async def count_workspace_provider_keys(
        self,
        workspace_id: int,
        active_only: bool = True,
    ) -> int:
        """Count provider keys for workspace."""
        query = select(StoredProviderKey).where(
            StoredProviderKey.workspace_id == workspace_id
        )

        if active_only:
            query = query.where(StoredProviderKey.is_active == True)  # noqa: E712

        result = await self.db.execute(query)
        return len(result.all())

    async def create_provider_key(self, **kwargs) -> StoredProviderKey:
        """Create new provider key."""
        key = StoredProviderKey(**kwargs)
        self.db.add(key)
        await self.db.flush()
        await self.db.refresh(key)
        return key

    async def update_provider_key(
        self,
        key: StoredProviderKey,
        **kwargs,
    ) -> StoredProviderKey:
        """Update provider key."""
        for attr, value in kwargs.items():
            setattr(key, attr, value)

        await self.db.flush()
        await self.db.refresh(key)
        return key

    async def delete_provider_key(self, key: StoredProviderKey) -> None:
        """Delete provider key."""
        await self.db.delete(key)
        await self.db.flush()
