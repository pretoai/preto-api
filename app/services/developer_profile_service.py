"""Developer profile service — CRUD for the DeveloperProfile model."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.developer_profile import DeveloperProfile


class DeveloperProfileService:
    """Manages developer profile creation, updates, and heartbeat recording."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_or_create_profile(
        self,
        user_id: int,
        workspace_id: int,
        onboarding_mode: str = "developer",
    ) -> DeveloperProfile:
        """Return the developer profile, creating it with defaults if absent."""
        result = await self.db.execute(
            select(DeveloperProfile).where(
                DeveloperProfile.user_id == user_id,
                DeveloperProfile.workspace_id == workspace_id,
            )
        )
        profile = result.scalar_one_or_none()

        if profile is None:
            profile = DeveloperProfile(
                user_id=user_id,
                workspace_id=workspace_id,
                onboarding_mode=onboarding_mode,
            )
            self.db.add(profile)
            await self.db.flush()
            await self.db.refresh(profile)

        return profile

    async def get_profile(
        self,
        user_id: int,
        workspace_id: int,
    ) -> DeveloperProfile | None:
        """Return the developer profile or None if it doesn't exist."""
        result = await self.db.execute(
            select(DeveloperProfile).where(
                DeveloperProfile.user_id == user_id,
                DeveloperProfile.workspace_id == workspace_id,
            )
        )
        return result.scalar_one_or_none()

    async def update_profile(
        self,
        profile: DeveloperProfile,
        **updates: object,
    ) -> DeveloperProfile:
        """Apply a dict of field updates to the profile."""
        allowed_fields = {
            "tools_enabled",
            "plan_types",
            "billing_modes",
            "privacy_send_prompts",
            "privacy_send_file_paths",
            "privacy_send_commands",
            "digest_enabled",
            "digest_day_of_week",
            "onboarding_mode",
            "onboarding_completed",
        }
        for field, value in updates.items():
            if field in allowed_fields and value is not None:
                setattr(profile, field, value)

        await self.db.flush()
        await self.db.refresh(profile)
        return profile

    async def update_tool_config(
        self,
        profile: DeveloperProfile,
        tool_name: str,
        plan_type: str = "",
        billing_mode: str = "",
        enabled: bool = True,
    ) -> DeveloperProfile:
        """Add or update a single tool's configuration on the profile."""
        tools = list(profile.tools_enabled or [])
        plan_types = dict(profile.plan_types or {})
        billing_modes = dict(profile.billing_modes or {})

        if enabled and tool_name not in tools:
            tools.append(tool_name)
        elif not enabled and tool_name in tools:
            tools.remove(tool_name)

        if plan_type:
            plan_types[tool_name] = plan_type
        if billing_mode:
            billing_modes[tool_name] = billing_mode

        profile.tools_enabled = tools
        profile.plan_types = plan_types
        profile.billing_modes = billing_modes

        await self.db.flush()
        await self.db.refresh(profile)
        return profile

    async def record_heartbeat(
        self,
        workspace_id: int,
        user_id: int,
        daemon_version: str,
        daemon_os: str = "",
    ) -> None:
        """Update the last_daemon_heartbeat_at timestamp for a profile.

        Creates the profile if it doesn't exist yet (daemon may heartbeat
        before the user visits the web dashboard).
        """
        profile = await self.get_or_create_profile(user_id, workspace_id)
        profile.last_daemon_heartbeat_at = datetime.now(UTC)
        profile.daemon_version = daemon_version
        if daemon_os:
            profile.daemon_os = daemon_os
        await self.db.flush()
