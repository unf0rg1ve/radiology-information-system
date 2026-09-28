"""add configurable AI providers and privacy-preserving request audit

Revision ID: 007_ai_providers
Revises: 006_add_device_downtime
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "007_ai_providers"
down_revision = "006_add_device_downtime"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_provider_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("provider", sa.String(30), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("base_url", sa.String(500)),
        sa.Column("encrypted_api_key", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "ai_request_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("provider_config_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("ai_provider_configs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("module", sa.String(40), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_request_logs_user_id", "ai_request_logs", ["user_id"])
    op.create_index("ix_ai_request_logs_module", "ai_request_logs", ["module"])
    op.create_index("ix_ai_request_logs_created_at", "ai_request_logs", ["created_at"])
    op.execute("""
        INSERT INTO ai_provider_configs
            (id, name, provider, model, base_url, encrypted_api_key, is_active, is_default, created_at, updated_at)
        VALUES
            ('70000000-0000-4000-8000-000000000001', 'Gemini (по умолчанию)', 'gemini',
             'gemini-2.5-flash', NULL, NULL, TRUE, TRUE, now(), now())
    """)


def downgrade():
    op.drop_table("ai_request_logs")
    op.drop_table("ai_provider_configs")
