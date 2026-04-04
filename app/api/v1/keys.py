"""API key endpoints (Preto keys + Provider keys with AES-256)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.keys import (
    PretoKeyCreate,
    PretoKeyCreateResponse,
    PretoKeyResponse,
    ProviderKeyCreate,
    ProviderKeyResponse,
    ProviderKeyUpdate,
    ProviderKeyWithDecryptedResponse,
)
from app.services.key_service import KeyService

router = APIRouter(prefix="/keys", tags=["keys"])


# Preto API Keys (Gap #11)


@router.post(
    "/preto",
    response_model=PretoKeyCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Preto API key (Gap #11)",
    description="Create new Preto API key. Max 10 keys per workspace. Full key shown only once.",
)
@require_permission("keys:write")
async def create_preto_key(
    request: PretoKeyCreate,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PretoKeyCreateResponse:
    """Create Preto API key (Gap #11)."""
    service = KeyService(db)

    try:
        full_key = await service.create_key(
            workspace_id=workspace.id,
            created_by_user_id=current_user.id,
            name=request.name,
            description=request.description,
        )
        await db.commit()

        # Get key details
        keys = await service.key_repo.get_workspace_keys(workspace.id)
        latest_key = keys[0]  # Most recent

        return PretoKeyCreateResponse(
            id=latest_key.id,
            name=latest_key.name,
            api_key=full_key,
            hint=latest_key.hint,
        )
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=str(e))


@router.get(
    "/preto",
    response_model=list[PretoKeyResponse],
    summary="Get Preto API keys",
    description="Get all Preto API keys for workspace.",
)
@require_permission("keys:read")
async def get_preto_keys(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> list[PretoKeyResponse]:
    """Get all Preto API keys."""
    service = KeyService(db)
    keys = await service.key_repo.get_workspace_keys(workspace.id, include_revoked=False)

    return [
        PretoKeyResponse(
            id=key.id,
            name=key.name,
            description=key.description,
            key_prefix=key.key_prefix,
            hint=key.hint,
            is_active=key.is_active,
            created_at=key.created_at.isoformat(),
            last_used_at=key.last_used_at.isoformat() if key.last_used_at else None,
        )
        for key in keys
    ]


@router.delete(
    "/preto/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Preto API key",
    description="Permanently delete Preto API key.",
)
@require_permission("keys:write")
async def delete_preto_key(
    key_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete Preto API key."""
    service = KeyService(db)

    try:
        await service.delete_key(key_id)
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# Provider Keys (with AES-256 encryption)


@router.post(
    "/provider",
    response_model=ProviderKeyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create provider API key with AES-256 encryption",
    description="Store provider API key (OpenAI, Anthropic, etc.) with AES-256 encryption.",
)
@require_permission("keys:write")
async def create_provider_key(
    request: ProviderKeyCreate,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProviderKeyResponse:
    """Create provider API key with AES-256 encryption."""
    service = KeyService(db)

    try:
        key = await service.create_provider_key(
            workspace_id=workspace.id,
            created_by_user_id=current_user.id,
            provider=request.provider,
            name=request.name,
            api_key=request.api_key,
        )
        await db.commit()

        return ProviderKeyResponse(**key)
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=str(e))


@router.get(
    "/provider",
    response_model=list[ProviderKeyResponse],
    summary="Get provider API keys",
    description="Get all provider API keys for workspace (encrypted, not decrypted).",
)
@require_permission("keys:read")
async def get_provider_keys(
    provider: str | None = None,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> list[ProviderKeyResponse]:
    """Get all provider API keys."""
    service = KeyService(db)
    keys = await service.key_repo.get_workspace_provider_keys(
        workspace.id,
        provider=provider,
        active_only=True,
    )

    return [
        ProviderKeyResponse(
            id=key.id,
            provider=key.provider,
            name=key.name,
            hint=key.key_hint,
            is_active=key.is_active,
            created_at=key.created_at.isoformat(),
        )
        for key in keys
    ]


@router.get(
    "/provider/{key_id}",
    response_model=ProviderKeyWithDecryptedResponse,
    summary="Get provider key with decrypted value",
    description="Get provider key with decrypted API key (use carefully, requires admin+).",
)
@require_permission("keys:decrypt")
async def get_provider_key_decrypted(
    key_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> ProviderKeyWithDecryptedResponse:
    """Get provider key with decrypted value (admin only)."""
    service = KeyService(db)

    try:
        key = await service.get_provider_key(key_id, decrypt=True)
        return ProviderKeyWithDecryptedResponse(**key)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.patch(
    "/provider/{key_id}",
    response_model=ProviderKeyResponse,
    summary="Update provider API key",
    description="Update provider key name or rotate API key.",
)
@require_permission("keys:write")
async def update_provider_key(
    key_id: int,
    request: ProviderKeyUpdate,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> ProviderKeyResponse:
    """Update provider API key."""
    service = KeyService(db)

    try:
        key = await service.update_provider_key(
            key_id=key_id,
            name=request.name,
            api_key=request.api_key,
        )
        await db.commit()

        return ProviderKeyResponse(**key)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post(
    "/provider/{key_id}/test",
    summary="Test provider API key connectivity",
    description="Validate a stored provider key by making a lightweight API call.",
)
@require_permission("keys:read")
async def test_provider_key(
    key_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Test provider API key connectivity."""
    service = KeyService(db)
    try:
        return await service.test_provider_key(key_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.delete(
    "/provider/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete provider API key",
    description="Permanently delete provider API key.",
)
@require_permission("keys:write")
async def delete_provider_key(
    key_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete provider API key."""
    service = KeyService(db)

    try:
        await service.delete_provider_key(key_id)
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
