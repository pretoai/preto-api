"""Unit tests for authentication service."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AccountLockedException, InvalidCredentialsException
from app.services.auth_service import AuthService


@pytest.mark.unit
@pytest.mark.asyncio
async def test_signup_creates_user_workspace_and_key(db_session: AsyncSession) -> None:
    """Test that signup creates user, workspace, and API key."""
    auth_service = AuthService(db_session)

    user, api_key = await auth_service.signup(
        email="signup_test@example.com",
        password="Password123!",
        name="Test User",
        workspace_name="Test Workspace",
    )

    # User created
    assert user.id is not None
    assert user.email == "signup_test@example.com"
    assert user.name == "Test User"
    assert user.email_verified is False

    # API key returned
    assert len(api_key) > 20


@pytest.mark.unit
@pytest.mark.asyncio
async def test_signup_duplicate_email_raises_error(db_session: AsyncSession) -> None:
    """Test that signup with duplicate email raises error."""
    auth_service = AuthService(db_session)

    # First signup
    await auth_service.signup(
        email="duplicate_test@example.com",
        password="Password123!",
        name="Test User",
    )

    # Second signup with same email
    with pytest.raises(ValueError, match="Email already registered"):
        await auth_service.signup(
            email="duplicate_test@example.com",
            password="Password123!",
            name="Another User",
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_login_successful(db_session: AsyncSession) -> None:
    """Test successful login returns tokens."""
    auth_service = AuthService(db_session)

    # Create user
    await auth_service.signup(
        email="login_test@example.com",
        password="Password123!",
        name="Test User",
    )

    # Login
    access_token, refresh_token, _ = await auth_service.login(
        email="login_test@example.com",
        password="Password123!",
        remember_me=False,
    )

    assert isinstance(access_token, str)
    assert isinstance(refresh_token, str)
    assert len(access_token) > 20
    assert len(refresh_token) > 20


@pytest.mark.unit
@pytest.mark.asyncio
async def test_login_invalid_credentials(db_session: AsyncSession) -> None:
    """Test login with invalid credentials raises error."""
    auth_service = AuthService(db_session)

    # Create user
    await auth_service.signup(
        email="invalid_creds_test@example.com",
        password="Password123!",
        name="Test User",
    )

    # Login with wrong password
    with pytest.raises(InvalidCredentialsException):
        await auth_service.login(
            email="invalid_creds_test@example.com",
            password="WrongPassword",
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_progressive_lockout(db_session: AsyncSession) -> None:
    """Test progressive account lockout after failed attempts."""
    auth_service = AuthService(db_session)

    # Create user
    await auth_service.signup(
        email="lockout_test@example.com",
        password="Password123!",
        name="Test User",
    )

    # Attempt 5 failed logins (should trigger 5-minute lockout)
    for _ in range(5):
        try:
            await auth_service.login(
                email="lockout_test@example.com",
                password="WrongPassword",
            )
        except InvalidCredentialsException:
            pass

    # 6th attempt should raise AccountLockedException
    with pytest.raises(AccountLockedException):
        await auth_service.login(
            email="lockout_test@example.com",
            password="Password123!",
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_remember_me_flag(db_session: AsyncSession) -> None:
    """Test remember_me creates longer-lived refresh token."""
    auth_service = AuthService(db_session)

    # Create user
    await auth_service.signup(
        email="remember_me_test@example.com",
        password="Password123!",
        name="Test User",
    )

    # Login with remember_me=True
    access_token, refresh_token, _ = await auth_service.login(
        email="remember_me_test@example.com",
        password="Password123!",
        remember_me=True,
    )

    # Tokens should be created
    assert access_token is not None
    assert refresh_token is not None

    # Check token in database has remember_me=True
    from app.repositories.token_repo import TokenRepository

    token_repo = TokenRepository(db_session)
    token = await token_repo.get_by_token(refresh_token)

    assert token is not None
    assert token.remember_me is True
