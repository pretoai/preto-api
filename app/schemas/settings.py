"""Settings schemas with data export and privacy (Gaps #3, #5)."""

from pydantic import BaseModel, Field


class PrivacySettingsUpdate(BaseModel):
    """Request to update privacy settings (Gap #3)."""

    log_prompts: bool | None = Field(None, description="Enable/disable prompt logging")
    log_completions: bool | None = Field(None, description="Enable/disable completion logging")


class PrivacySettingsResponse(BaseModel):
    """Privacy settings response (Gap #3)."""

    log_prompts: bool
    log_completions: bool
    deletion_queued: bool = Field(
        False,
        description="Whether prompt deletion has been queued",
    )
    message: str | None = Field(
        None,
        description="Message about deletion status",
    )


class GeneralSettingsUpdate(BaseModel):
    """Request to update general settings."""

    timezone: str | None = Field(None, description="Workspace timezone (IANA format)")
    monthly_budget: int | None = Field(None, ge=0, description="Monthly budget in cents")


class GeneralSettingsResponse(BaseModel):
    """General settings response."""

    timezone: str
    monthly_budget: int | None


class DataExportRequest(BaseModel):
    """Request to export all data (Gap #5 - GDPR compliance)."""

    format: str = Field("json", description="Export format (json or csv)")


class DataExportResponse(BaseModel):
    """Data export response (Gap #5)."""

    export_id: str
    status: str
    message: str
    requested_by: int
    requested_at: str
