"""
Auth test helpers — create test users/workspaces and generate tokens.

These helpers work with the SQLite in-memory DB used by the test suite.
They are intentionally lightweight; prefer using them via conftest fixtures
rather than calling them directly in every test.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember


# ---------------------------------------------------------------------------
# In-memory model builders (no DB required)
# ---------------------------------------------------------------------------


def build_user(
    id: int = 1,
    email: str = "user@test.com",
    name: str = "Test User",
    password: str = "Password1!",
    email_verified: bool = True,
    is_active: bool = True,
    failed_login_attempts: int = 0,
    locked_until: datetime | None = None,
) -> User:
    """Build a User ORM instance without persisting to DB."""
    user = User()
    user.id = id
    user.email = email.lower()
    user.name = name
    user.password_hash = hash_password(password)
    user.email_verified = email_verified
    user.email_verified_at = datetime.now(UTC) if email_verified else None
    user.verification_token = None if email_verified else "test-verify-token-123"
    user.is_active = is_active
    user.is_superuser = False
    user.failed_login_attempts = failed_login_attempts
    user.locked_until = locked_until
    user.last_login_at = None
    user.last_failed_login = None
    user.oauth_provider = None
    user.oauth_provider_id = None
    user.reset_token = None
    user.reset_token_expires = None
    user.created_at = datetime.now(UTC) - timedelta(hours=1)
    user.updated_at = datetime.now(UTC) - timedelta(hours=1)
    return user


def build_workspace(
    id: int = 1,
    name: str = "Test Workspace",
    plan: str = "free",
    is_active: bool = True,
) -> Workspace:
    """Build a Workspace ORM instance without persisting to DB."""
    ws = Workspace()
    ws.id = id
    ws.name = name
    ws.slug = name.lower().replace(" ", "-")
    ws.plan = plan
    ws.is_active = is_active
    ws.log_prompts = True
    ws.log_completions = True
    ws.monthly_budget = None
    ws.budget_enforcement_mode = "none"
    ws.timezone = "UTC"
    ws.deletion_scheduled_at = None
    ws.deletion_requested_by = None
    ws.deletion_reason = None
    ws.invite_link_token = None
    ws.invite_link_expires_at = None
    ws.monthly_spend_cap = None
    ws.razorpay_customer_id = None
    ws.stripe_customer_id = None
    ws.stripe_subscription_id = None
    ws.plan_updated_at = None
    ws.created_at = datetime.now(UTC) - timedelta(hours=1)
    ws.updated_at = datetime.now(UTC) - timedelta(hours=1)
    return ws


def build_member(
    id: int = 1,
    workspace_id: int = 1,
    user_id: int = 1,
    role: str = "owner",
) -> WorkspaceMember:
    """Build a WorkspaceMember ORM instance without persisting to DB."""
    member = WorkspaceMember()
    member.id = id
    member.workspace_id = workspace_id
    member.user_id = user_id
    member.role = role
    member.created_at = datetime.now(UTC) - timedelta(hours=1)
    member.updated_at = datetime.now(UTC) - timedelta(hours=1)
    return member


# ---------------------------------------------------------------------------
# DB helpers (require async session)
# ---------------------------------------------------------------------------


async def create_user(
    db: AsyncSession,
    email: str = "user@test.com",
    password: str = "Password1!",
    name: str = "Test User",
    email_verified: bool = True,
) -> User:
    """Persist a user to the test DB and return the instance."""
    user = User(
        email=email.lower(),
        password_hash=hash_password(password),
        name=name,
        email_verified=email_verified,
        email_verified_at=datetime.now(UTC) if email_verified else None,
        verification_token=None if email_verified else "test-verify-token-123",
        is_active=True,
        is_superuser=False,
        failed_login_attempts=0,
        locked_until=None,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def create_workspace(
    db: AsyncSession,
    name: str = "Test Workspace",
    plan: str = "free",
) -> Workspace:
    """Persist a workspace to the test DB and return the instance."""
    from slugify import slugify

    ws = Workspace(
        name=name,
        slug=slugify(name),
        plan=plan,
        is_active=True,
        log_prompts=True,
        log_completions=True,
        timezone="UTC",
        budget_enforcement_mode="none",
    )
    db.add(ws)
    await db.flush()
    await db.refresh(ws)
    return ws


async def create_member(
    db: AsyncSession,
    workspace_id: int,
    user_id: int,
    role: str = "owner",
) -> WorkspaceMember:
    """Persist a workspace member to the test DB and return the instance."""
    member = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=user_id,
        role=role,
    )
    db.add(member)
    await db.flush()
    await db.refresh(member)
    return member


async def create_user_with_workspace(
    db: AsyncSession,
    email: str = "owner@test.com",
    password: str = "Password1!",
    workspace_name: str = "Test Workspace",
    plan: str = "free",
    role: str = "owner",
) -> tuple[User, Workspace, WorkspaceMember]:
    """Create user + workspace + membership in one call. Returns all three."""
    user = await create_user(db, email=email, password=password)
    workspace = await create_workspace(db, name=workspace_name, plan=plan)
    member = await create_member(db, workspace_id=workspace.id, user_id=user.id, role=role)
    return user, workspace, member


# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------


def make_access_token(user_id: int, extra: dict[str, Any] | None = None) -> str:
    """Create a valid access token (HS256) for the given user_id."""
    payload: dict[str, Any] = {"sub": str(user_id)}
    if extra:
        payload.update(extra)
    return create_access_token(payload)


def make_expired_token(user_id: int) -> str:
    """Create an access token that expired 1 second ago."""
    from jose import jwt

    from app.config import settings

    payload = {
        "sub": str(user_id),
        "exp": datetime.now(UTC) - timedelta(seconds=1),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def auth_headers(
    user_id: int, workspace_id: int | None = None, token: str | None = None
) -> dict[str, str]:
    """Return Authorization + optional X-Workspace-Id headers."""
    t = token or make_access_token(user_id)
    headers = {"Authorization": f"Bearer {t}"}
    if workspace_id is not None:
        headers["X-Workspace-Id"] = str(workspace_id)
    return headers
