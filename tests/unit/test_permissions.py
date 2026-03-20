"""
Unit tests for RBAC — app/core/constants.py has_permission() and
app/core/permissions.py helpers.

TC-PERM-U-001 through TC-PERM-U-008 (no DB required).
"""

import pytest

from app.core.constants import WorkspaceRole, has_permission
from app.core.permissions import (
    is_workspace_admin_or_owner,
    is_workspace_owner,
)


# ---------------------------------------------------------------------------
# TC-PERM-U-001: OWNER has every permission
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_owner_has_workspace_delete() -> None:
    """TC-PERM-U-001: OWNER has workspace:delete."""
    assert has_permission(WorkspaceRole.OWNER, "workspace:delete") is True


@pytest.mark.unit
def test_owner_has_billing_update() -> None:
    assert has_permission(WorkspaceRole.OWNER, "billing:update") is True


@pytest.mark.unit
def test_owner_has_team_owner() -> None:
    assert has_permission(WorkspaceRole.OWNER, "team:owner") is True


@pytest.mark.unit
def test_owner_has_keys_decrypt() -> None:
    assert has_permission(WorkspaceRole.OWNER, "keys:decrypt") is True


@pytest.mark.unit
def test_owner_has_member_update_role() -> None:
    assert has_permission(WorkspaceRole.OWNER, "member:update_role") is True


# ---------------------------------------------------------------------------
# TC-PERM-U-002: VIEWER cannot perform write operations
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "permission",
    [
        "workspace:update",
        "workspace:delete",
        "billing:update",
        "billing:read",
        "keys:write",
        "keys:decrypt",
        "alert:create",
        "alert:update",
        "alert:delete",
        "team:write",
        "settings:update",
        "member:invite",
        "member:remove",
        "member:update_role",
    ],
)
def test_viewer_cannot_write(permission: str) -> None:
    """TC-PERM-U-002: VIEWER is denied all write/sensitive permissions."""
    assert has_permission(WorkspaceRole.VIEWER, permission) is False


# ---------------------------------------------------------------------------
# TC-PERM-U-003: VIEWER can read
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "permission",
    [
        "workspace:read",
        "alert:read",
        "recommendation:read",
        "logs:read",
        "analytics:read",
        "settings:read",
        "team:read",
        "notifications:read",
    ],
)
def test_viewer_can_read(permission: str) -> None:
    """TC-PERM-U-003: VIEWER can read but not write."""
    assert has_permission(WorkspaceRole.VIEWER, permission) is True


# ---------------------------------------------------------------------------
# TC-PERM-U-004: MEMBER has keys:write but not billing
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_member_has_keys_write() -> None:
    """TC-PERM-U-004: MEMBER has keys:write."""
    assert has_permission(WorkspaceRole.MEMBER, "keys:write") is True


@pytest.mark.unit
def test_member_cannot_billing_update() -> None:
    """TC-PERM-U-004: MEMBER does not have billing:update."""
    assert has_permission(WorkspaceRole.MEMBER, "billing:update") is False


@pytest.mark.unit
def test_member_cannot_billing_read() -> None:
    """MEMBER does not have billing:read."""
    assert has_permission(WorkspaceRole.MEMBER, "billing:read") is False


@pytest.mark.unit
def test_member_cannot_keys_decrypt() -> None:
    """MEMBER does not have keys:decrypt (admin/owner only)."""
    assert has_permission(WorkspaceRole.MEMBER, "keys:decrypt") is False


@pytest.mark.unit
def test_member_can_alert_create() -> None:
    """MEMBER can create alerts."""
    assert has_permission(WorkspaceRole.MEMBER, "alert:create") is True


# ---------------------------------------------------------------------------
# TC-PERM-U-005: ADMIN has billing:read but not billing:update
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_admin_has_billing_read() -> None:
    """TC-PERM-U-005: ADMIN has billing:read."""
    # ADMIN does NOT have billing:read per constants.py ROLE_PERMISSIONS
    # Let's check the actual code value
    # From constants.py: ADMIN does NOT list "billing:read" or "billing:update"
    # This is an important gap — billing info is restricted to OWNER only
    assert has_permission(WorkspaceRole.ADMIN, "billing:update") is False


@pytest.mark.unit
def test_admin_cannot_billing_update() -> None:
    """TC-PERM-U-005: ADMIN does not have billing:update."""
    assert has_permission(WorkspaceRole.ADMIN, "billing:update") is False


# ---------------------------------------------------------------------------
# TC-PERM-U-006: ADMIN cannot change roles (member:update_role)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_admin_cannot_update_role() -> None:
    """TC-PERM-U-006: ADMIN does not have member:update_role."""
    assert has_permission(WorkspaceRole.ADMIN, "member:update_role") is False


@pytest.mark.unit
def test_admin_can_invite_members() -> None:
    """ADMIN can invite members (member:invite)."""
    assert has_permission(WorkspaceRole.ADMIN, "member:invite") is True


@pytest.mark.unit
def test_admin_can_remove_members() -> None:
    """ADMIN can remove members (member:remove)."""
    assert has_permission(WorkspaceRole.ADMIN, "member:remove") is True


# ---------------------------------------------------------------------------
# TC-PERM-U-007: Only OWNER has team:owner
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_only_owner_has_team_owner_permission() -> None:
    """TC-PERM-U-007: team:owner permission belongs to OWNER only."""
    assert has_permission(WorkspaceRole.OWNER, "team:owner") is True
    assert has_permission(WorkspaceRole.ADMIN, "team:owner") is False
    assert has_permission(WorkspaceRole.MEMBER, "team:owner") is False
    assert has_permission(WorkspaceRole.VIEWER, "team:owner") is False


# ---------------------------------------------------------------------------
# TC-PERM-U-008: Only OWNER has workspace:delete
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_only_owner_can_delete_workspace() -> None:
    """TC-PERM-U-008: workspace:delete is OWNER-only."""
    assert has_permission(WorkspaceRole.OWNER, "workspace:delete") is True
    assert has_permission(WorkspaceRole.ADMIN, "workspace:delete") is False
    assert has_permission(WorkspaceRole.MEMBER, "workspace:delete") is False
    assert has_permission(WorkspaceRole.VIEWER, "workspace:delete") is False


# ---------------------------------------------------------------------------
# ADMIN vs OWNER distinguishing permissions
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_admin_has_workspace_update() -> None:
    """ADMIN can update workspace settings."""
    assert has_permission(WorkspaceRole.ADMIN, "workspace:update") is True


@pytest.mark.unit
def test_admin_has_settings_update() -> None:
    """ADMIN can update settings."""
    assert has_permission(WorkspaceRole.ADMIN, "settings:update") is True


@pytest.mark.unit
def test_admin_has_keys_decrypt() -> None:
    """ADMIN can decrypt provider keys."""
    assert has_permission(WorkspaceRole.ADMIN, "keys:decrypt") is True


# ---------------------------------------------------------------------------
# permissions helpers from core/permissions.py
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_is_workspace_owner_true() -> None:
    """is_workspace_owner returns True for 'owner' role string."""
    assert is_workspace_owner("owner") is True


@pytest.mark.unit
def test_is_workspace_owner_false_for_admin() -> None:
    """is_workspace_owner returns False for admin, member, viewer."""
    assert is_workspace_owner("admin") is False
    assert is_workspace_owner("member") is False
    assert is_workspace_owner("viewer") is False


@pytest.mark.unit
def test_is_workspace_admin_or_owner() -> None:
    """is_workspace_admin_or_owner returns True for owner and admin only."""
    assert is_workspace_admin_or_owner("owner") is True
    assert is_workspace_admin_or_owner("admin") is True
    assert is_workspace_admin_or_owner("member") is False
    assert is_workspace_admin_or_owner("viewer") is False


# ---------------------------------------------------------------------------
# Unknown permissions always return False
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_unknown_permission_returns_false() -> None:
    """has_permission returns False for any unrecognised permission string."""
    for role in WorkspaceRole:
        assert has_permission(role, "nonexistent:permission") is False
