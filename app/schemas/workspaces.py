"""Workspace schemas with deletion support (Gap #2 CRITICAL)."""

from pydantic import BaseModel, Field


class WorkspaceResponse(BaseModel):
    """Workspace response."""

    id: int
    name: str
    slug: str
    plan: str
    timezone: str
    monthly_budget: int | None
    log_prompts: bool
    log_completions: bool
    is_active: bool
    deletion_scheduled_at: str | None
    created_at: str


class WorkspaceCreate(BaseModel):
    """Request to create workspace."""

    name: str = Field(..., min_length=1, max_length=255, description="Workspace name")


class WorkspaceUpdate(BaseModel):
    """Request to update workspace."""

    name: str | None = Field(None, min_length=1, max_length=255)
    timezone: str | None = Field(None, description="Workspace timezone")
    monthly_budget: int | None = Field(None, ge=0, description="Monthly budget in cents")


# Workspace Deletion (Gap #2 CRITICAL)


class WorkspaceDeletionRequest(BaseModel):
    """Request to schedule workspace deletion (Gap #2)."""

    reason: str | None = Field(
        None,
        max_length=1000,
        description="Optional reason for deletion",
    )
    confirmation: str = Field(
        ...,
        description="Must match workspace name to confirm deletion",
    )


class WorkspaceDeletionResponse(BaseModel):
    """Workspace deletion schedule response (Gap #2)."""

    workspace_id: int
    status: str
    deletion_at: str
    grace_period_hours: int
    message: str


class WorkspaceDeletionCancelResponse(BaseModel):
    """Workspace deletion cancellation response (Gap #2)."""

    workspace_id: int
    status: str
    message: str
