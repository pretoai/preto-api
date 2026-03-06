"""RBAC (Role-Based Access Control) utilities."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from fastapi import HTTPException, status

from app.core.constants import WorkspaceRole, has_permission


def require_permission(permission: str) -> Callable:
    """
    Decorator to require specific permission.

    Args:
        permission: Permission string (e.g., "workspace:delete")

    Returns:
        Decorated function

    Raises:
        HTTPException: If user doesn't have permission
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            # Extract current_member from kwargs
            current_member = kwargs.get("current_member")

            # Debug
            print(f"🔍 Permission check for {func.__name__}")
            print(f"   current_member: {current_member}")
            print(f"   kwargs keys: {list(kwargs.keys())}")
            print(f"   all kwargs: {kwargs}")

            if not current_member:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Workspace membership required",
                )

            # Check permission
            role = WorkspaceRole(current_member.role)
            has_perm = has_permission(role, permission)

            print(f"   role: {role.value}")
            print(f"   permission required: {permission}")
            print(f"   has_permission: {has_perm}")

            if not has_perm:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Permission denied: {permission} requires {role.value} role or higher",
                )

            return await func(*args, **kwargs)

        return wrapper

    return decorator


def require_role(required_role: WorkspaceRole) -> Callable:
    """
    Decorator to require specific role or higher.

    Role hierarchy: VIEWER < MEMBER < ADMIN < OWNER

    Args:
        required_role: Minimum required role

    Returns:
        Decorated function

    Raises:
        HTTPException: If user doesn't have required role
    """
    role_hierarchy = {
        WorkspaceRole.VIEWER: 0,
        WorkspaceRole.MEMBER: 1,
        WorkspaceRole.ADMIN: 2,
        WorkspaceRole.OWNER: 3,
    }

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            # Extract current_member from kwargs
            current_member = kwargs.get("current_member")

            if not current_member:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Workspace membership required",
                )

            # Check role hierarchy
            user_role = WorkspaceRole(current_member.role)
            user_level = role_hierarchy.get(user_role, 0)
            required_level = role_hierarchy.get(required_role, 99)

            if user_level < required_level:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Role {required_role.value} or higher required (you have {user_role.value})",
                )

            return await func(*args, **kwargs)

        return wrapper

    return decorator


def is_workspace_owner(member_role: str) -> bool:
    """
    Check if member is workspace owner.

    Args:
        member_role: Member role string

    Returns:
        True if owner
    """
    return member_role == WorkspaceRole.OWNER.value


def is_workspace_admin_or_owner(member_role: str) -> bool:
    """
    Check if member is admin or owner.

    Args:
        member_role: Member role string

    Returns:
        True if admin or owner
    """
    return member_role in [WorkspaceRole.ADMIN.value, WorkspaceRole.OWNER.value]
