"""OAuth service for Google and GitHub authentication."""

from urllib.parse import urlencode

import httpx
from slugify import slugify
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.constants import PlanTier, WorkspaceRole
from app.models.user import User
from app.models.workspace import Workspace
from app.repositories.member_repo import MemberRepository
from app.repositories.user_repo import UserRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.services.key_service import KeyService


class OAuthService:
    """Service for OAuth authentication operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.user_repo = UserRepository(db)
        self.workspace_repo = WorkspaceRepository(db)
        self.member_repo = MemberRepository(db)
        self.key_service = KeyService(db)

    @staticmethod
    def get_google_auth_url(redirect_uri: str, state: str) -> str:
        """Build Google OAuth authorization URL."""
        params = {
            "client_id": settings.google_client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "online",
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

    @staticmethod
    async def exchange_google_code(code: str, redirect_uri: str) -> dict:
        """Exchange authorization code for Google user info."""
        async with httpx.AsyncClient() as client:
            token_response = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            token_response.raise_for_status()
            token_data = token_response.json()

            userinfo_response = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token_data['access_token']}"},
            )
            userinfo_response.raise_for_status()
            userinfo = userinfo_response.json()

        return {
            "email": userinfo.get("email"),
            "name": userinfo.get("name"),
            "sub": userinfo.get("sub"),
            "picture": userinfo.get("picture"),
            "email_verified": userinfo.get("email_verified", False),
        }

    @staticmethod
    def get_github_auth_url(redirect_uri: str, state: str) -> str:
        """Build GitHub OAuth authorization URL."""
        params = {
            "client_id": settings.github_client_id,
            "redirect_uri": redirect_uri,
            "scope": "user:email",
            "state": state,
        }
        return f"https://github.com/login/oauth/authorize?{urlencode(params)}"

    @staticmethod
    async def exchange_github_code(code: str, redirect_uri: str) -> dict:
        """Exchange authorization code for GitHub user info."""
        async with httpx.AsyncClient() as client:
            token_response = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "code": code,
                    "client_id": settings.github_client_id,
                    "client_secret": settings.github_client_secret,
                    "redirect_uri": redirect_uri,
                },
            )
            token_response.raise_for_status()
            token_data = token_response.json()

            access_token = token_data.get("access_token")
            if not access_token:
                raise ValueError("GitHub OAuth failed: no access token returned")

            auth_headers = {"Authorization": f"Bearer {access_token}"}

            user_response = await client.get(
                "https://api.github.com/user",
                headers=auth_headers,
            )
            user_response.raise_for_status()
            user_data = user_response.json()

            email = user_data.get("email")
            if not email:
                emails_response = await client.get(
                    "https://api.github.com/user/emails",
                    headers=auth_headers,
                )
                emails_response.raise_for_status()
                emails = emails_response.json()
                primary = next(
                    (e for e in emails if e.get("primary") and e.get("verified")),
                    None,
                )
                if primary:
                    email = primary["email"]

        return {
            "email": email,
            "name": user_data.get("name") or user_data.get("login"),
            "sub": str(user_data.get("id")),
            "picture": user_data.get("avatar_url"),
            "email_verified": True,
        }

    async def find_or_create_oauth_user(
        self,
        email: str,
        name: str,
        provider: str,
        provider_id: str,
        avatar_url: str | None = None,
    ) -> tuple[User, Workspace]:
        """
        Find existing user by OAuth provider, link by email, or create new user+workspace.

        Returns:
            Tuple of (user, workspace)
        """
        # 1. Look up by oauth_provider + oauth_provider_id
        user = await self.user_repo.get_by_oauth_provider(provider, provider_id)

        if user is None and email:
            # 2. Look up by email — link existing account to this OAuth provider
            user = await self.user_repo.get_by_email(email)
            if user:
                await self.user_repo.update(
                    user,
                    oauth_provider=provider,
                    oauth_provider_id=provider_id,
                    avatar_url=avatar_url or user.avatar_url,
                )

        if user is None:
            # 3. Create new user
            user = await self.user_repo.create(
                email=email.lower(),
                name=name,
                oauth_provider=provider,
                oauth_provider_id=provider_id,
                avatar_url=avatar_url,
                email_verified=True,
                password_hash=None,
            )

            workspace_name = f"{name}'s Workspace"
            slug = slugify(workspace_name)
            counter = 1
            original_slug = slug
            while await self.workspace_repo.get_by_slug(slug):
                slug = f"{original_slug}-{counter}"
                counter += 1

            workspace = await self.workspace_repo.create(
                name=workspace_name,
                slug=slug,
                plan=PlanTier.FREE.value,
            )

            await self.member_repo.create(
                workspace_id=workspace.id,
                user_id=user.id,
                role=WorkspaceRole.OWNER.value,
            )

            await self.key_service.create_key(
                workspace_id=workspace.id,
                created_by_user_id=user.id,
                name="Default API Key",
                description="Auto-generated on signup",
            )
        else:
            await self.user_repo.update_last_login(user)

        await self.db.flush()

        memberships = await self.member_repo.get_user_workspaces(user.id)
        if not memberships:
            raise ValueError("User has no workspace")
        workspace = memberships[0][1]

        await self.db.commit()

        return user, workspace
