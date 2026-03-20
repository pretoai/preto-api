"""Unit tests for WorkspaceService (workspace CRUD and deletion grace period)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.member_repo import MemberRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.services.auth_service import AuthService
from app.services.workspace_service import WorkspaceService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _create_user_with_workspace(
    db_session: AsyncSession,
    email: str,
    name: str = "Test User",
    workspace_name: str = "Test Workspace",
) -> tuple:
    """Create a user + workspace + owner member via AuthService.signup().

    Returns (user, workspace).
    """
    auth = AuthService(db_session)
    user, _api_key = await auth.signup(
        email=email,
        password="Password123!",
        name=name,
        workspace_name=workspace_name,
    )
    ws_repo = WorkspaceRepository(db_session)
    workspaces = await ws_repo.get_user_workspaces(user.id)
    workspace = workspaces[0]
    return user, workspace


# ---------------------------------------------------------------------------
# get_user_workspaces
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_user_workspaces_returns_list(db_session: AsyncSession) -> None:
    """get_user_workspaces returns a list containing the user's workspace."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_list@example.com",
        workspace_name="WS List Workspace",
    )

    service = WorkspaceService(db_session)
    result = await service.get_user_workspaces(user.id)

    assert isinstance(result, list)
    assert len(result) >= 1

    ws_dict = next((ws for ws in result if ws["id"] == workspace.id), None)
    assert ws_dict is not None
    assert ws_dict["name"] == "WS List Workspace"
    assert ws_dict["is_active"] is True
    assert ws_dict["deletion_scheduled_at"] is None
    assert "slug" in ws_dict
    assert "plan" in ws_dict
    assert "created_at" in ws_dict


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_user_workspaces_empty_for_unknown_user(db_session: AsyncSession) -> None:
    """get_user_workspaces returns an empty list for a user with no workspaces."""
    service = WorkspaceService(db_session)
    result = await service.get_user_workspaces(999999)

    assert result == []


# ---------------------------------------------------------------------------
# create_workspace
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_workspace_success(db_session: AsyncSession) -> None:
    """create_workspace creates a workspace and adds the owner as a member."""
    user, _ws = await _create_user_with_workspace(
        db_session,
        email="ws_create_owner@example.com",
        workspace_name="WS Create Seed",
    )

    service = WorkspaceService(db_session)
    result = await service.create_workspace(
        name="Brand New Workspace",
        owner_user_id=user.id,
    )

    assert result["id"] is not None
    assert result["name"] == "Brand New Workspace"
    assert result["slug"] == "brand-new-workspace"
    assert result["is_active"] is True
    assert result["deletion_scheduled_at"] is None

    # Verify owner membership was created in DB
    member_repo = MemberRepository(db_session)
    member = await member_repo.get_by_workspace_and_user(result["id"], user.id)
    assert member is not None
    assert member.role == "owner"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_workspace_slug_generated_from_name(db_session: AsyncSession) -> None:
    """Workspace slug is derived from the provided name (lowercased, spaces to dashes)."""
    user, _ws = await _create_user_with_workspace(
        db_session,
        email="ws_slug_owner@example.com",
        workspace_name="WS Slug Seed",
    )

    service = WorkspaceService(db_session)
    result = await service.create_workspace(
        name="My Cool Workspace",
        owner_user_id=user.id,
    )

    assert result["slug"] == "my-cool-workspace"


# ---------------------------------------------------------------------------
# get_workspace
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_workspace_success(db_session: AsyncSession) -> None:
    """get_workspace returns workspace details for a valid workspace_id."""
    _user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_get@example.com",
        workspace_name="WS Get Workspace",
    )

    service = WorkspaceService(db_session)
    result = await service.get_workspace(workspace.id)

    assert result["id"] == workspace.id
    assert result["name"] == workspace.name


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_workspace_not_found_raises(db_session: AsyncSession) -> None:
    """get_workspace raises ValueError when the workspace does not exist."""
    service = WorkspaceService(db_session)

    with pytest.raises(ValueError, match="Workspace not found"):
        await service.get_workspace(999999)


# ---------------------------------------------------------------------------
# update_workspace (update_workspace_settings)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_update_workspace_settings_success(db_session: AsyncSession) -> None:
    """update_workspace correctly updates name, timezone, and monthly_budget."""
    _user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_update@example.com",
        workspace_name="WS Update Workspace",
    )

    service = WorkspaceService(db_session)
    result = await service.update_workspace(
        workspace_id=workspace.id,
        name="Updated Workspace Name",
        timezone="America/New_York",
        monthly_budget=5000,
    )

    assert result["name"] == "Updated Workspace Name"
    assert result["slug"] == "updated-workspace-name"
    assert result["timezone"] == "America/New_York"
    assert result["monthly_budget"] == 5000


@pytest.mark.unit
@pytest.mark.asyncio
async def test_update_workspace_partial_update(db_session: AsyncSession) -> None:
    """update_workspace applies only the provided fields and leaves others unchanged."""
    _user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_partial_update@example.com",
        workspace_name="WS Partial Update",
    )

    service = WorkspaceService(db_session)
    # Only update timezone
    result = await service.update_workspace(
        workspace_id=workspace.id,
        timezone="Asia/Tokyo",
    )

    assert result["timezone"] == "Asia/Tokyo"
    # Name and slug should remain unchanged
    assert result["name"] == "WS Partial Update"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_update_workspace_not_found_raises(db_session: AsyncSession) -> None:
    """update_workspace raises ValueError when the workspace does not exist."""
    service = WorkspaceService(db_session)

    with pytest.raises(ValueError, match="Workspace not found"):
        await service.update_workspace(workspace_id=999999, name="Ghost Workspace")


# ---------------------------------------------------------------------------
# schedule_deletion (72h grace period)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_schedule_deletion_sets_72h_flag(db_session: AsyncSession) -> None:
    """schedule_deletion sets deletion_scheduled_at approximately 72 hours in the future."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_delete_schedule@example.com",
        workspace_name="WS Delete Schedule",
    )

    service = WorkspaceService(db_session)
    before = datetime.now(UTC)
    result = await service.schedule_deletion(
        workspace_id=workspace.id,
        requested_by_user_id=user.id,
        reason="Testing deletion grace period",
    )
    after = datetime.now(UTC)

    assert result["workspace_id"] == workspace.id
    assert result["status"] == "scheduled"
    assert result["grace_period_hours"] == 72
    assert "deletion_at" in result
    assert "message" in result

    # Verify deletion_scheduled_at is ≈ now + 72h in DB
    ws_repo = WorkspaceRepository(db_session)
    updated_ws = await ws_repo.get_by_id(workspace.id)
    assert updated_ws is not None
    assert updated_ws.deletion_scheduled_at is not None

    deletion_at = updated_ws.deletion_scheduled_at
    if deletion_at.tzinfo is None:
        deletion_at = deletion_at.replace(tzinfo=UTC)

    # Must be between (before + 71h59m) and (after + 72h01m) to allow for clock drift
    assert deletion_at >= before + timedelta(hours=71, minutes=59)
    assert deletion_at <= after + timedelta(hours=72, minutes=1)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_schedule_deletion_sets_requested_by(db_session: AsyncSession) -> None:
    """schedule_deletion records which user requested the deletion."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_delete_by@example.com",
        workspace_name="WS Delete By",
    )

    service = WorkspaceService(db_session)
    await service.schedule_deletion(
        workspace_id=workspace.id,
        requested_by_user_id=user.id,
    )

    ws_repo = WorkspaceRepository(db_session)
    updated_ws = await ws_repo.get_by_id(workspace.id)
    assert updated_ws is not None
    assert updated_ws.deletion_requested_by == user.id


@pytest.mark.unit
@pytest.mark.asyncio
async def test_schedule_deletion_already_scheduled_raises(db_session: AsyncSession) -> None:
    """schedule_deletion raises ValueError when deletion is already scheduled."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_double_schedule@example.com",
        workspace_name="WS Double Schedule",
    )

    service = WorkspaceService(db_session)
    await service.schedule_deletion(
        workspace_id=workspace.id,
        requested_by_user_id=user.id,
    )

    with pytest.raises(ValueError, match="deletion already scheduled"):
        await service.schedule_deletion(
            workspace_id=workspace.id,
            requested_by_user_id=user.id,
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_schedule_deletion_workspace_not_found_raises(db_session: AsyncSession) -> None:
    """schedule_deletion raises ValueError when workspace does not exist."""
    service = WorkspaceService(db_session)

    with pytest.raises(ValueError, match="Workspace not found"):
        await service.schedule_deletion(workspace_id=999999, requested_by_user_id=1)


# ---------------------------------------------------------------------------
# cancel_deletion
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_deletion_clears_flag(db_session: AsyncSession) -> None:
    """cancel_deletion clears deletion_scheduled_at, making it None."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_cancel_delete@example.com",
        workspace_name="WS Cancel Delete",
    )

    service = WorkspaceService(db_session)
    await service.schedule_deletion(
        workspace_id=workspace.id,
        requested_by_user_id=user.id,
    )

    result = await service.cancel_deletion(
        workspace_id=workspace.id,
        cancelled_by_user_id=user.id,
    )

    assert result["workspace_id"] == workspace.id
    assert result["status"] == "active"
    assert "message" in result

    # Verify deletion fields are cleared in DB
    ws_repo = WorkspaceRepository(db_session)
    updated_ws = await ws_repo.get_by_id(workspace.id)
    assert updated_ws is not None
    assert updated_ws.deletion_scheduled_at is None
    assert updated_ws.deletion_requested_by is None
    assert updated_ws.deletion_reason is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_deletion_no_pending_raises(db_session: AsyncSession) -> None:
    """cancel_deletion raises ValueError when no deletion is scheduled."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_cancel_no_pending@example.com",
        workspace_name="WS Cancel No Pending",
    )

    service = WorkspaceService(db_session)
    with pytest.raises(ValueError, match="No deletion scheduled"):
        await service.cancel_deletion(
            workspace_id=workspace.id,
            cancelled_by_user_id=user.id,
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_deletion_after_grace_period_raises(db_session: AsyncSession) -> None:
    """cancel_deletion raises ValueError when the grace period has already expired."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_cancel_expired@example.com",
        workspace_name="WS Cancel Expired",
    )

    # Manually set deletion_scheduled_at to a past timestamp
    ws_repo = WorkspaceRepository(db_session)
    ws_obj = await ws_repo.get_by_id(workspace.id)
    assert ws_obj is not None
    past_time = datetime.now(UTC) - timedelta(hours=1)
    await ws_repo.update(
        ws_obj,
        deletion_scheduled_at=past_time,
        deletion_requested_by=user.id,
    )

    service = WorkspaceService(db_session)
    with pytest.raises(ValueError, match="Grace period has expired"):
        await service.cancel_deletion(
            workspace_id=workspace.id,
            cancelled_by_user_id=user.id,
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_deletion_workspace_not_found_raises(db_session: AsyncSession) -> None:
    """cancel_deletion raises ValueError when workspace does not exist."""
    service = WorkspaceService(db_session)

    with pytest.raises(ValueError, match="Workspace not found"):
        await service.cancel_deletion(workspace_id=999999, cancelled_by_user_id=1)


# ---------------------------------------------------------------------------
# schedule_deletion return value structure
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_schedule_deletion_return_value_structure(db_session: AsyncSession) -> None:
    """schedule_deletion return dict contains all expected keys."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_delete_struct@example.com",
        workspace_name="WS Delete Struct",
    )

    service = WorkspaceService(db_session)
    result = await service.schedule_deletion(
        workspace_id=workspace.id,
        requested_by_user_id=user.id,
        reason="Structured test",
    )

    expected_keys = {"workspace_id", "status", "deletion_at", "grace_period_hours", "message"}
    assert expected_keys.issubset(result.keys())
    assert result["status"] == "scheduled"
    assert result["grace_period_hours"] == 72


# ---------------------------------------------------------------------------
# cancel_deletion return value structure
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_deletion_return_value_structure(db_session: AsyncSession) -> None:
    """cancel_deletion return dict contains workspace_id, status, and message."""
    user, workspace = await _create_user_with_workspace(
        db_session,
        email="ws_cancel_struct@example.com",
        workspace_name="WS Cancel Struct",
    )

    service = WorkspaceService(db_session)
    await service.schedule_deletion(workspace_id=workspace.id, requested_by_user_id=user.id)
    result = await service.cancel_deletion(
        workspace_id=workspace.id,
        cancelled_by_user_id=user.id,
    )

    expected_keys = {"workspace_id", "status", "message"}
    assert expected_keys.issubset(result.keys())
    assert result["workspace_id"] == workspace.id
    assert result["status"] == "active"
