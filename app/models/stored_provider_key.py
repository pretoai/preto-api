"""Stored provider key model (encrypted with AES-256)."""

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class StoredProviderKey(Base, TimestampMixin):
    """Stored provider API key model with AES-256 encryption.

    Provider keys (OpenAI, Anthropic, etc.) are encrypted at rest using AES-256.
    Only the encrypted value is stored; the plaintext key is never persisted.
    """

    __tablename__ = "stored_provider_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Foreign Keys
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Provider Details
    provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )  # openai, anthropic, cohere, etc.

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )  # User-friendly name (e.g., "Production OpenAI Key")

    # Encrypted Key (AES-256)
    encrypted_key: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )  # Base64-encoded encrypted key

    # Key Metadata
    key_hint: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )  # Last 4 chars for identification

    # Status
    is_active: Mapped[bool] = mapped_column(
        default=True,
        nullable=False,
    )

    def __repr__(self) -> str:
        """String representation."""
        return f"<StoredProviderKey(id={self.id}, provider={self.provider}, hint=...{self.key_hint})>"
