"""add device downtime windows

Revision ID: 006_add_device_downtime
Revises: 005_add_archive_tables
Create Date: 2026-09-26
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID


revision = "006_add_device_downtime"
down_revision = "005_add_archive_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "device_downtime",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("device_id", UUID(as_uuid=True), sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("ends_at > starts_at", name="ck_device_downtime_positive_window"),
    )
    op.create_index(
        "ix_device_downtime_device_window",
        "device_downtime",
        ["device_id", "starts_at", "ends_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_device_downtime_device_window", table_name="device_downtime")
    op.drop_table("device_downtime")
