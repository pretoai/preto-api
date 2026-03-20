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


# ---------------------------------------------------------------------------
# TC-AUTH-U-006 / TC-AUTH-U-007 / TC-AUTH-U-008: Lockout tier boundaries
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_lockout_tier1_exactly_5_failures(db_session: AsyncSession) -> None:
    """TC-AUTH-U-006: 5th failure triggers Tier-1 lockout (5 minutes).

    Boundary test: exactly 5 failures → locked_until ≈ now + 5 min.
    """
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.models.user import User

    auth_service = AuthService(db_session)
    await auth_service.signup(
        email="lockout_tier1@example.com",
        password="Password123!",
        name="Tier1 User",
    )

    # Make 4 failures first
    for _ in range(4):
        try:
            await auth_service.login("lockout_tier1@example.com", "WrongPassword")
        except Exception:
            pass

    # 5th failure triggers tier-1 lockout
    before = datetime.now(UTC)
    try:
        await auth_service.login("lockout_tier1@example.com", "WrongPassword")
    except Exception:
        pass
    after = datetime.now(UTC)

    from app.repositories.user_repo import UserRepository

    user_repo = UserRepository(db_session)
    user = await user_repo.get_by_email("lockout_tier1@example.com")
    assert user is not None
    assert user.failed_login_attempts == 5
    assert user.locked_until is not None

    locked = user.locked_until
    if locked.tzinfo is None:
        locked = locked.replace(tzinfo=UTC)
    # Locked until ≈ now + 5 minutes (within ±30s tolerance)
    assert locked >= before + timedelta(minutes=4, seconds=30)
    assert locked <= after + timedelta(minutes=5, seconds=30)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_lockout_tier2_10_failures(db_session: AsyncSession) -> None:
    """TC-AUTH-U-007: 10th failure triggers Tier-2 lockout (30 minutes)."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.models.user import User
    from app.repositories.user_repo import UserRepository

    auth_service = AuthService(db_session)
    await auth_service.signup(
        email="lockout_tier2@example.com",
        password="Password123!",
        name="Tier2 User",
    )

    # Set failed_login_attempts=9 and clear any lock directly in DB
    user_repo = UserRepository(db_session)
    user = await user_repo.get_by_email("lockout_tier2@example.com")
    assert user is not None
    user.failed_login_attempts = 9
    user.locked_until = None
    await db_session.flush()
    await db_session.refresh(user)

    # 10th failure should trigger tier-2 lockout
    before = datetime.now(UTC)
    try:
        await auth_service.login("lockout_tier2@example.com", "WrongPassword")
    except Exception:
        pass
    after = datetime.now(UTC)

    user = await user_repo.get_by_email("lockout_tier2@example.com")
    assert user is not None
    assert user.failed_login_attempts == 10
    assert user.locked_until is not None

    locked = user.locked_until
    if locked.tzinfo is None:
        locked = locked.replace(tzinfo=UTC)
    # Locked until ≈ now + 30 minutes (±30s tolerance)
    assert locked >= before + timedelta(minutes=29, seconds=30)
    assert locked <= after + timedelta(minutes=30, seconds=30)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_lockout_tier3_15_failures(db_session: AsyncSession) -> None:
    """TC-AUTH-U-008: 15th failure triggers Tier-3 lockout (24 hours)."""
    from datetime import UTC, datetime, timedelta

    from app.repositories.user_repo import UserRepository

    auth_service = AuthService(db_session)
    await auth_service.signup(
        email="lockout_tier3@example.com",
        password="Password123!",
        name="Tier3 User",
    )

    # Set failed_login_attempts=14 and clear lock
    user_repo = UserRepository(db_session)
    user = await user_repo.get_by_email("lockout_tier3@example.com")
    assert user is not None
    user.failed_login_attempts = 14
    user.locked_until = None
    await db_session.flush()
    await db_session.refresh(user)

    # 15th failure should trigger tier-3 lockout
    before = datetime.now(UTC)
    try:
        await auth_service.login("lockout_tier3@example.com", "WrongPassword")
    except Exception:
        pass
    after = datetime.now(UTC)

    user = await user_repo.get_by_email("lockout_tier3@example.com")
    assert user is not None
    assert user.failed_login_attempts == 15
    assert user.locked_until is not None

    locked = user.locked_until
    if locked.tzinfo is None:
        locked = locked.replace(tzinfo=UTC)
    # Locked until ≈ now + 24 hours (±60s tolerance)
    assert locked >= before + timedelta(hours=23, minutes=59)
    assert locked <= after + timedelta(hours=24, minutes=1)


# ---------------------------------------------------------------------------
# TC-AUTH-U-011: remember_me=False → 30-day refresh token
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_remember_me_false_30_day_token(db_session: AsyncSession) -> None:
    """TC-AUTH-U-011: remember_me=False gives a 30-day refresh token."""
    from datetime import UTC, datetime, timedelta

    from app.repositories.token_repo import TokenRepository

    auth_service = AuthService(db_session)
    await auth_service.signup(
        email="no_remember@example.com",
        password="Password123!",
        name="No Remember",
    )
    _, refresh_token, _ = await auth_service.login(
        email="no_remember@example.com",
        password="Password123!",
        remember_me=False,
    )

    token_repo = TokenRepository(db_session)
    token = await token_repo.get_by_token(refresh_token)
    assert token is not None
    assert token.remember_me is False

    expires = token.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    now = datetime.now(UTC)
    # Should expire in ~30 days (±60s)
    assert expires >= now + timedelta(days=29, hours=23, minutes=59)
    assert expires <= now + timedelta(days=30, minutes=1)


# ---------------------------------------------------------------------------
# TC-AUTH-U-013: Refresh token returns new access token
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_refresh_access_token_success(db_session: AsyncSession) -> None:
    """TC-AUTH-U-013: Valid refresh token returns a new access token."""
    auth_service = AuthService(db_session)
    await auth_service.signup(
        email="refresh_test@example.com",
        password="Password123!",
        name="Refresh User",
    )
    access_token1, refresh_token, _ = await auth_service.login(
        email="refresh_test@example.com",
        password="Password123!",
    )

    access_token2 = await auth_service.refresh_access_token(refresh_token)

    assert isinstance(access_token2, str)
    assert len(access_token2) > 20
    # Tokens may be identical if both are issued within the same second (same exp claim)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_refresh_access_token_invalid_raises(db_session: AsyncSession) -> None:
    """TC-AUTH-U-014: Invalid/unknown refresh token raises ValueError."""
    auth_service = AuthService(db_session)

    with pytest.raises(ValueError, match="Invalid refresh token"):
        await auth_service.refresh_access_token("totally-bogus-token")


# ---------------------------------------------------------------------------
# TC-AUTH-U-018: Logout revokes single refresh token
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_logout_revokes_refresh_token(db_session: AsyncSession) -> None:
    """TC-AUTH-U-018: logout() marks the refresh token as revoked."""
    from app.repositories.token_repo import TokenRepository

    auth_service = AuthService(db_session)
    await auth_service.signup(
        email="logout_test@example.com",
        password="Password123!",
        name="Logout User",
    )
    _, refresh_token, _ = await auth_service.login(
        email="logout_test@example.com",
        password="Password123!",
    )

    await auth_service.logout(refresh_token)

    token_repo = TokenRepository(db_session)
    token = await token_repo.get_by_token(refresh_token)
    assert token is None or token.is_revoked is True

    # Subsequent refresh with same token must fail
    with pytest.raises(ValueError):
        await auth_service.refresh_access_token(refresh_token)


# ---------------------------------------------------------------------------
# TC-AUTH-U-019: Logout all devices
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_logout_all_devices_revokes_all_tokens(db_session: AsyncSession) -> None:
    """TC-AUTH-U-019: logout_all_devices() revokes every token for the user."""
    from app.repositories.token_repo import TokenRepository

    auth_service = AuthService(db_session)
    await auth_service.signup(
        email="logout_all@example.com",
        password="Password123!",
        name="Logout All",
    )
    # Create three separate sessions with unique tokens inserted directly
    from datetime import UTC, datetime, timedelta

    from app.repositories.token_repo import TokenRepository
    from app.repositories.user_repo import UserRepository

    user_repo = UserRepository(db_session)
    user = await user_repo.get_by_email("logout_all@example.com")
    assert user is not None

    token_repo = TokenRepository(db_session)
    tokens = []
    for i in range(3):
        rt_value = f"test-refresh-token-{i}-unique"
        await token_repo.create(
            user_id=user.id,
            token=rt_value,
            expires_at=datetime.now(UTC) + timedelta(days=30),
            remember_me=False,
        )
        tokens.append(rt_value)

    await auth_service.logout_all_devices(user.id)

    token_repo = TokenRepository(db_session)
    for rt in tokens:
        token = await token_repo.get_by_token(rt)
        assert token is None or token.is_revoked is True
