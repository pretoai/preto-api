"""Onboarding schemas."""

from pydantic import BaseModel


class OnboardingStatusResponse(BaseModel):
    """Onboarding status response."""

    workspace_id: int
    completion_percentage: int
    steps: dict
    is_complete: bool


class FirstRequestResponse(BaseModel):
    """First request polling response."""

    has_request: bool
    details: dict | None


class QuickStartGuideResponse(BaseModel):
    """Quick start guide response."""

    examples: dict
    docs_url: str
    api_key_hint: str | None
