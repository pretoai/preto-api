"""Security utilities: password hashing, JWT, AES-256 encryption, API key generation."""

import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.fernet import Fernet
from jose import jwt
from passlib.context import CryptContext

from app.config import settings

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# AES-256 encryption (for provider API keys)
_fernet: Fernet | None = None


def get_fernet() -> Fernet:
    """Get or create Fernet instance for AES-256 encryption."""
    global _fernet
    if _fernet is None:
        # Ensure key is properly formatted as 32-byte base64
        key = settings.aes_encryption_key.encode()
        if len(key) != 44:  # Base64 encoded 32 bytes = 44 chars
            # If not base64, derive a proper key
            key = base64.urlsafe_b64encode(key[:32].ljust(32, b"0"))
        _fernet = Fernet(key)
    return _fernet


# API Key Hashing (SHA-256 — must match preto-proxy's HashAPIKey function)


def hash_api_key(api_key: str) -> str:
    """Hash a Preto API key using SHA-256 hex digest.

    Must stay in sync with preto-proxy internal/auth/crypto.go HashAPIKey().
    """
    return hashlib.sha256(api_key.encode()).hexdigest()


# Password Hashing


def hash_password(password: str) -> str:
    """
    Hash password using bcrypt.

    Args:
        password: Plain text password

    Returns:
        Hashed password
    """
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify password against hash.

    Args:
        plain_password: Plain text password
        hashed_password: Hashed password

    Returns:
        True if password matches
    """
    return pwd_context.verify(plain_password, hashed_password)


# JWT Token Generation


def create_access_token(
    data: dict[str, Any],
    expires_delta: timedelta | None = None,
) -> str:
    """
    Create JWT access token.

    Args:
        data: Token payload data
        expires_delta: Token expiration time

    Returns:
        Encoded JWT token
    """
    to_encode = data.copy()

    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(
            minutes=settings.jwt_access_token_expire_minutes
        )

    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(
    data: dict[str, Any],
    remember_me: bool = False,
) -> str:
    """
    Create JWT refresh token.

    Args:
        data: Token payload data
        remember_me: If True, use longer expiration (Gap #8)

    Returns:
        Encoded JWT token
    """
    to_encode = data.copy()

    # Remember me: 30d short, 90d long (Gap #8)
    if remember_me:
        expire = datetime.now(UTC) + timedelta(
            days=settings.jwt_refresh_token_expire_days_long
        )
    else:
        expire = datetime.now(UTC) + timedelta(
            days=settings.jwt_refresh_token_expire_days_short
        )

    to_encode.update({"exp": expire, "type": "refresh", "remember_me": remember_me})
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any]:
    """
    Decode and verify JWT token.

    Args:
        token: JWT token

    Returns:
        Token payload

    Raises:
        JWTError: If token is invalid
    """
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])


# AES-256 Encryption (for provider API keys)


def encrypt_api_key(api_key: str) -> str:
    """
    Encrypt API key using AES-256.

    Args:
        api_key: Plain text API key

    Returns:
        Encrypted API key (base64 encoded)
    """
    fernet = get_fernet()
    encrypted = fernet.encrypt(api_key.encode())
    return base64.urlsafe_b64encode(encrypted).decode()


def decrypt_api_key(encrypted_key: str) -> str:
    """
    Decrypt API key using AES-256.

    Args:
        encrypted_key: Encrypted API key (base64 encoded)

    Returns:
        Plain text API key

    Raises:
        Exception: If decryption fails
    """
    fernet = get_fernet()
    encrypted_bytes = base64.urlsafe_b64decode(encrypted_key.encode())
    decrypted = fernet.decrypt(encrypted_bytes)
    return decrypted.decode()


# Preto API Key Generation (Gap #11)


def generate_api_key() -> tuple[str, str, str, str]:
    """
    Generate Preto API key.

    Format: pk_live_<32 alphanumeric chars>
    or: pk_test_<32 alphanumeric chars>

    Returns:
        Tuple of (full_key, prefix, key_hash, hint)
        - full_key: The actual key to return to user (only shown once)
        - prefix: "pk_live" or "pk_test" for indexing
        - key_hash: Hashed key for storage
        - hint: Last 4 characters for display
    """
    # Generate 32 random alphanumeric characters
    import string
    alphabet = string.ascii_letters + string.digits  # a-zA-Z0-9
    random_part = ''.join(secrets.choice(alphabet) for _ in range(32))

    # Use live prefix in production, test otherwise
    prefix = "pk_live" if settings.is_production else "pk_test"

    # Full key
    full_key = f"{prefix}_{random_part}"

    # Hash for storage — SHA-256 to match preto-proxy lookup
    key_hash = hash_api_key(full_key)

    # Hint (last 4 chars)
    hint = random_part[-4:]

    return full_key, prefix, key_hash, hint


def verify_api_key(plain_key: str, key_hash: str) -> bool:
    """
    Verify API key against its SHA-256 hash.

    Args:
        plain_key: Plain text API key
        key_hash: SHA-256 hex digest stored at key creation

    Returns:
        True if key matches
    """
    return hash_api_key(plain_key) == key_hash


# Token Generation (generic)


def generate_token(length: int = 32) -> str:
    """
    Generate random token for email verification, password reset, etc.

    Args:
        length: Token length in bytes (default 32)

    Returns:
        URL-safe random token
    """
    return secrets.token_urlsafe(length)


# Unsubscribe tokens (HMAC-SHA256, no expiry — stable per user)


def generate_unsubscribe_token(user_id: int) -> str:
    """Generate a stable HMAC-SHA256 unsubscribe token for a user.

    Format: ``{user_id}.{hex_signature}``

    The token is deterministic — the same user always gets the same token,
    which makes it safe to embed in emails without storing.
    """
    import hmac as _hmac

    payload = f"{user_id}:{settings.jwt_secret_key}"
    sig = _hmac.new(
        settings.jwt_secret_key.encode(),
        payload.encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"{user_id}.{sig}"


def decode_unsubscribe_token(token: str) -> int | None:
    """Verify an unsubscribe token and return the user_id, or None if invalid."""
    import hmac as _hmac

    if "." not in token:
        return None
    raw_uid, _ = token.split(".", 1)
    try:
        user_id = int(raw_uid)
    except ValueError:
        return None
    expected = generate_unsubscribe_token(user_id)
    if _hmac.compare_digest(token, expected):
        return user_id
    return None
