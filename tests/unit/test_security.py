"""
Unit tests for app/core/security.py.

TC-SEC-U-001 through TC-SEC-U-007 (no DB required).

NOTE: The code uses HS256 (not RS256 as stated in the design spec).
All assertions here reflect the actual code behaviour.
"""

import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from jose import JWTError, jwt

from app.config import settings
from app.core.security import (
    create_access_token,
    decode_token,
    decrypt_api_key,
    encrypt_api_key,
    generate_api_key,
    hash_api_key,
    hash_password,
    verify_api_key,
    verify_password,
)


# ---------------------------------------------------------------------------
# TC-SEC-U-001: Valid HS256 JWT decodes correctly
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_valid_token_decodes_correctly() -> None:
    """TC-SEC-U-001: Valid HS256 JWT decodes with expected payload fields."""
    # NOTE: code uses HS256, not RS256 as in the design spec.
    token = create_access_token({"sub": "42", "workspace_id": 7})
    payload = decode_token(token)

    assert payload["sub"] == "42"
    assert payload["workspace_id"] == 7
    assert payload["type"] == "access"
    assert "exp" in payload


@pytest.mark.unit
def test_access_token_algorithm_is_hs256() -> None:
    """Confirm algorithm is HS256 (code) not RS256 (design spec)."""
    token = create_access_token({"sub": "1"})
    # Decode without verification to inspect header
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "HS256"


# ---------------------------------------------------------------------------
# TC-SEC-U-002: Expired JWT raises JWTError
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_expired_token_raises_jwt_error() -> None:
    """TC-SEC-U-002: Token that expired 1 second ago raises JWTError."""
    expired_payload = {
        "sub": "1",
        "type": "access",
        "exp": datetime.now(UTC) - timedelta(seconds=1),
    }
    token = jwt.encode(expired_payload, settings.jwt_secret_key, algorithm="HS256")

    with pytest.raises(JWTError):
        decode_token(token)


# ---------------------------------------------------------------------------
# TC-SEC-U-003: Tampered JWT raises JWTError
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_tampered_token_raises_jwt_error() -> None:
    """TC-SEC-U-003: Modifying token payload invalidates signature."""
    token = create_access_token({"sub": "1"})
    # Flip one character in the payload segment
    parts = token.split(".")
    assert len(parts) == 3
    payload_b64 = parts[1]
    # Corrupt a byte
    tampered_b64 = payload_b64[:-1] + ("A" if payload_b64[-1] != "A" else "B")
    tampered_token = ".".join([parts[0], tampered_b64, parts[2]])

    with pytest.raises(JWTError):
        decode_token(tampered_token)


# ---------------------------------------------------------------------------
# TC-SEC-U-004: Wrong secret raises JWTError
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wrong_secret_raises_jwt_error() -> None:
    """TC-SEC-U-004: Token signed with wrong secret is rejected."""
    token = jwt.encode(
        {"sub": "1", "type": "access"},
        "totally-wrong-secret-key-32-chars0",
        algorithm="HS256",
    )
    with pytest.raises(JWTError):
        decode_token(token)


# ---------------------------------------------------------------------------
# TC-SEC-U-005: API key hash is SHA-256 (must match proxy HashAPIKey)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_hash_api_key_is_sha256() -> None:
    """TC-SEC-U-005: hash_api_key returns lowercase SHA-256 hex digest."""
    raw = "pk_test_abcdefghijklmnopqrstuvwxyz123456"
    expected = hashlib.sha256(raw.encode()).hexdigest()
    assert hash_api_key(raw) == expected


@pytest.mark.unit
def test_hash_api_key_deterministic() -> None:
    """Same input always produces the same hash."""
    key = "pk_test_consistentkey0000000000000"
    assert hash_api_key(key) == hash_api_key(key)


@pytest.mark.unit
def test_verify_api_key_correct() -> None:
    """verify_api_key returns True when hash matches."""
    raw = "pk_test_verifytest0000000000000000"
    stored_hash = hash_api_key(raw)
    assert verify_api_key(raw, stored_hash) is True


@pytest.mark.unit
def test_verify_api_key_wrong_key_returns_false() -> None:
    """verify_api_key returns False for wrong key."""
    raw = "pk_test_original00000000000000000"
    stored_hash = hash_api_key(raw)
    assert verify_api_key("pk_test_differentkey000000000000", stored_hash) is False


# ---------------------------------------------------------------------------
# TC-SEC-U-006: AES-256 encryption/decryption roundtrip
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_encrypt_decrypt_roundtrip() -> None:
    """TC-SEC-U-006: encrypt_api_key → decrypt_api_key recovers original."""
    plaintext = "sk-openai-real-key-value-abc123"
    encrypted = encrypt_api_key(plaintext)
    decrypted = decrypt_api_key(encrypted)

    assert decrypted == plaintext
    assert encrypted != plaintext  # must not be stored in clear


@pytest.mark.unit
def test_encrypt_produces_different_ciphertext_each_time() -> None:
    """Fernet includes random IV so each encryption is unique."""
    plaintext = "sk-anthropic-key-test"
    enc1 = encrypt_api_key(plaintext)
    enc2 = encrypt_api_key(plaintext)
    assert enc1 != enc2  # different IV → different ciphertext
    # Both must decrypt to the same original
    assert decrypt_api_key(enc1) == plaintext
    assert decrypt_api_key(enc2) == plaintext


# ---------------------------------------------------------------------------
# TC-SEC-U-007: bcrypt password hash verification
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_hash_and_verify_password_correct() -> None:
    """TC-SEC-U-007: Correct password verifies against its bcrypt hash."""
    password = "Password1!"
    hashed = hash_password(password)
    assert verify_password(password, hashed) is True


@pytest.mark.unit
def test_verify_wrong_password_returns_false() -> None:
    """Wrong password does not verify."""
    hashed = hash_password("Password1!")
    assert verify_password("WrongPassword!", hashed) is False


@pytest.mark.unit
def test_hash_is_not_plaintext() -> None:
    """Hash must not equal the original password."""
    password = "Password1!"
    assert hash_password(password) != password


# ---------------------------------------------------------------------------
# generate_api_key format tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_generate_api_key_format() -> None:
    """Generated API key has correct prefix and length."""
    full_key, prefix, key_hash, hint = generate_api_key()

    # In test/dev environment, prefix should be pk_test
    assert prefix in ("pk_test", "pk_live")
    assert full_key.startswith(f"{prefix}_")

    random_part = full_key[len(prefix) + 1 :]
    assert len(random_part) == 32
    assert random_part.isalnum()


@pytest.mark.unit
def test_generate_api_key_hint_is_last_4_chars() -> None:
    """Hint must be the last 4 characters of the random part."""
    full_key, prefix, _hash, hint = generate_api_key()
    random_part = full_key[len(prefix) + 1 :]
    assert hint == random_part[-4:]


@pytest.mark.unit
def test_generate_api_key_hash_matches_full_key() -> None:
    """Stored hash must match SHA-256 of the full key."""
    full_key, _prefix, key_hash, _hint = generate_api_key()
    assert key_hash == hash_api_key(full_key)


@pytest.mark.unit
def test_generate_api_key_unique() -> None:
    """Two calls produce different keys."""
    key1, _, _, _ = generate_api_key()
    key2, _, _, _ = generate_api_key()
    assert key1 != key2
