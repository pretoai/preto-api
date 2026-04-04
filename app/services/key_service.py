"""API key service with generation and management (Gap #11)."""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import PlanLimitExceededException
from app.core.security import decrypt_api_key, encrypt_api_key, generate_api_key
from app.repositories.key_repo import KeyRepository


class KeyService:
    """Service for API key operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.key_repo = KeyRepository(db)

    async def create_key(
        self,
        workspace_id: int,
        created_by_user_id: int,
        name: str,
        description: str | None = None,
        monthly_budget_usd: float | None = None,
        tpm_limit: int | None = None,
        rpm_limit: int | None = None,
        allowed_models: list[str] | None = None,
    ) -> str:
        """
        Create new API key for workspace (Gap #11, enhanced WS9).

        Args:
            workspace_id: Workspace ID
            created_by_user_id: User ID creating the key
            name: Key name
            description: Optional key description
            monthly_budget_usd: Per-key monthly budget in USD (WS9)
            tpm_limit: Per-key tokens per minute limit (WS9)
            rpm_limit: Per-key requests per minute limit (WS9)
            allowed_models: List of allowed model names (WS9)

        Returns:
            Full API key (only shown once)

        Raises:
            PlanLimitExceededException: If max keys limit exceeded
        """
        # Check workspace key limit
        key_count = await self.key_repo.count_workspace_keys(
            workspace_id,
            active_only=True,
        )

        if key_count >= settings.max_api_keys_per_workspace:
            raise PlanLimitExceededException(
                "max_api_keys",
                settings.max_api_keys_per_workspace,
            )

        # Generate API key
        full_key, prefix, key_hash, hint = generate_api_key()

        # Store key with enhanced fields
        await self.key_repo.create(
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            name=name,
            description=description,
            key_prefix=prefix,
            key_hash=key_hash,
            hint=hint,
            monthly_budget_usd=monthly_budget_usd,
            tpm_limit=tpm_limit,
            rpm_limit=rpm_limit,
            allowed_models=allowed_models,
        )

        return full_key

    async def revoke_key(
        self,
        key_id: int,
        revoked_by_user_id: int,
    ) -> None:
        """
        Revoke API key.

        Args:
            key_id: API key ID
            revoked_by_user_id: User ID revoking the key

        Raises:
            ValueError: If key not found
        """
        key = await self.key_repo.get_by_id(key_id)
        if not key:
            raise ValueError("API key not found")

        await self.key_repo.revoke(key, revoked_by_user_id)

    async def delete_key(self, key_id: int) -> None:
        """
        Delete API key permanently.

        Args:
            key_id: API key ID

        Raises:
            ValueError: If key not found
        """
        key = await self.key_repo.get_by_id(key_id)
        if not key:
            raise ValueError("API key not found")

        await self.key_repo.delete(key)

    # Provider Keys (with AES-256 encryption)

    async def create_provider_key(
        self,
        workspace_id: int,
        created_by_user_id: int,
        provider: str,
        name: str,
        api_key: str,
    ) -> dict:
        """
        Create new provider API key with AES-256 encryption.

        Args:
            workspace_id: Workspace ID
            created_by_user_id: User ID creating the key
            provider: Provider name (openai, anthropic, etc.)
            name: User-friendly name
            api_key: Plain text provider API key

        Returns:
            Dict with key ID and metadata (not the plain key)

        Raises:
            PlanLimitExceededException: If max keys limit exceeded
        """
        # Check workspace key limit
        key_count = await self.key_repo.count_workspace_provider_keys(
            workspace_id,
            active_only=True,
        )

        if key_count >= settings.max_provider_keys_per_workspace:
            raise PlanLimitExceededException(
                "max_provider_keys",
                settings.max_provider_keys_per_workspace,
            )

        # Encrypt API key
        encrypted_key = encrypt_api_key(api_key)

        # Generate hint (last 4 chars)
        hint = api_key[-4:] if len(api_key) >= 4 else "****"

        # Store encrypted key
        key = await self.key_repo.create_provider_key(
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            provider=provider,
            name=name,
            encrypted_key=encrypted_key,
            key_hint=hint,
        )

        return {
            "id": key.id,
            "provider": key.provider,
            "name": key.name,
            "hint": key.key_hint,
            "is_active": key.is_active,
            "created_at": key.created_at.isoformat(),
        }

    async def get_provider_key(
        self,
        key_id: int,
        decrypt: bool = False,
    ) -> dict:
        """
        Get provider key by ID.

        Args:
            key_id: Provider key ID
            decrypt: If True, return decrypted key (use carefully!)

        Returns:
            Provider key dict

        Raises:
            ValueError: If key not found
        """
        key = await self.key_repo.get_provider_key_by_id(key_id)
        if not key:
            raise ValueError("Provider key not found")

        result = {
            "id": key.id,
            "provider": key.provider,
            "name": key.name,
            "hint": key.key_hint,
            "is_active": key.is_active,
            "created_at": key.created_at.isoformat(),
        }

        if decrypt:
            result["api_key"] = decrypt_api_key(key.encrypted_key)

        return result

    async def update_provider_key(
        self,
        key_id: int,
        name: str | None = None,
        api_key: str | None = None,
    ) -> dict:
        """
        Update provider key.

        Args:
            key_id: Provider key ID
            name: New name (optional)
            api_key: New API key (optional, will be encrypted)

        Returns:
            Updated provider key dict

        Raises:
            ValueError: If key not found
        """
        key = await self.key_repo.get_provider_key_by_id(key_id)
        if not key:
            raise ValueError("Provider key not found")

        update_data = {}
        if name is not None:
            update_data["name"] = name
        if api_key is not None:
            update_data["encrypted_key"] = encrypt_api_key(api_key)
            update_data["key_hint"] = api_key[-4:] if len(api_key) >= 4 else "****"

        if update_data:
            key = await self.key_repo.update_provider_key(key, **update_data)

        return {
            "id": key.id,
            "provider": key.provider,
            "name": key.name,
            "hint": key.key_hint,
            "is_active": key.is_active,
        }

    async def delete_provider_key(self, key_id: int) -> None:
        """
        Delete provider key permanently.

        Args:
            key_id: Provider key ID

        Raises:
            ValueError: If key not found
        """
        key = await self.key_repo.get_provider_key_by_id(key_id)
        if not key:
            raise ValueError("Provider key not found")

        await self.key_repo.delete_provider_key(key)

    async def test_provider_key(self, key_id: int) -> dict:
        """
        Test provider key connectivity by making a lightweight API call.

        Args:
            key_id: Provider key ID

        Returns:
            Dict with "valid" bool and optional "error" message

        Raises:
            ValueError: If key not found
        """
        key = await self.key_repo.get_provider_key_by_id(key_id)
        if not key:
            raise ValueError("Provider key not found")

        api_key = decrypt_api_key(key.encrypted_key)
        provider = key.provider

        try:
            if provider == "openai":
                return await self._test_openai_key(api_key)
            elif provider == "anthropic":
                return await self._test_anthropic_key(api_key)
            elif provider == "google":
                return await self._test_gemini_key(api_key)
            else:
                # For other providers, assume valid if key is non-empty
                return {"valid": bool(api_key), "message": "Validation not implemented for this provider"}
        except Exception as e:
            return {"valid": False, "error": str(e)}

    async def _test_openai_key(self, api_key: str) -> dict:
        """Validate OpenAI API key by listing models."""
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code == 200:
                return {"valid": True}
            return {"valid": False, "error": resp.json().get("error", {}).get("message", "Invalid key")}

    async def _test_anthropic_key(self, api_key: str) -> dict:
        """Validate Anthropic API key via models endpoint."""
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.anthropic.com/v1/models",
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            )
            if resp.status_code == 200:
                return {"valid": True}
            return {"valid": False, "error": "Invalid Anthropic API key"}

    async def _test_gemini_key(self, api_key: str) -> dict:
        """Validate Gemini API key by listing models."""
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
            )
            if resp.status_code == 200:
                return {"valid": True}
            error_msg = "Invalid Gemini API key"
            try:
                error_data = resp.json()
                if "error" in error_data:
                    error_msg = error_data["error"].get("message", error_msg)
            except Exception:
                pass
            return {"valid": False, "error": error_msg}
