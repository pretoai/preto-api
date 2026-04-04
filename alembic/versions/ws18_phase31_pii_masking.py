"""Phase 3.1: PII Masking & Document Compliance Layer.

Adds:
- pii_masking_rules table (three-level rule hierarchy: workspace/document_type/feature_tag)
- document_types table (predefined + custom document type registry per workspace)
- document_pii_masking_enabled column on workspaces
- pii_masking_template column on workspaces

Revision ID: ws18001
Revises: ws17001
Create Date: 2026-04-04 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "ws18001"
down_revision = "ws17001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- pii_masking_rules ---
    op.create_table(
        "pii_masking_rules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "rule_level",
            sa.String(20),
            nullable=False,
            comment="workspace | document_type | feature_tag",
        ),
        sa.Column(
            "scope_value",
            sa.String(100),
            nullable=True,
            comment="doc type key or feature tag; NULL for workspace-level rules",
        ),
        sa.Column("entity_rules", JSONB, nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_unique_constraint(
        "uq_pii_masking_rules_workspace_level_scope",
        "pii_masking_rules",
        ["workspace_id", "rule_level", "scope_value"],
    )

    # --- document_types ---
    op.create_table(
        "document_types",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("type_key", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("is_predefined", sa.Boolean(), default=False, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_unique_constraint(
        "uq_document_types_workspace_type_key",
        "document_types",
        ["workspace_id", "type_key"],
    )

    # --- workspaces: new PII columns ---
    op.add_column(
        "workspaces",
        sa.Column(
            "document_pii_masking_enabled",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.add_column(
        "workspaces",
        sa.Column("pii_masking_template", sa.String(50), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workspaces", "pii_masking_template")
    op.drop_column("workspaces", "document_pii_masking_enabled")
    op.drop_table("document_types")
    op.drop_table("pii_masking_rules")
