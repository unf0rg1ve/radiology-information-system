"""add archive tables and archived columns

Revision ID: 005_add_archive_tables
Revises: 004_add_notifications_cleared_at
Create Date: 2026-06-29

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "005_add_archive_tables"
down_revision = "004_add_notifications_cleared_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add archived columns to patients
    op.add_column("patients", sa.Column("archived", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("patients", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_patients_archived", "patients", ["archived"])

    # Add archived columns + issued_at to orders
    op.add_column("orders", sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("archived", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("orders", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_orders_archived", "orders", ["archived"])

    # Add archived columns to reports
    op.add_column("reports", sa.Column("archived", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("reports", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_reports_archived", "reports", ["archived"])

    # Create archive_queue table
    op.create_table(
        "archive_queue",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_archive_queue_patient_id", "archive_queue", ["patient_id"])
    op.create_index("ix_archive_queue_status", "archive_queue", ["status"])

    # Create archive_log table
    op.create_table(
        "archive_log",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", UUID(as_uuid=True), nullable=False),
        sa.Column("archive_path", sa.Text(), nullable=False),
        sa.Column("archive_hash", sa.String(64), nullable=False),
        sa.Column("archive_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_archive_log_patient_id", "archive_log", ["patient_id"])


def downgrade() -> None:
    op.drop_table("archive_log")
    op.drop_table("archive_queue")
    op.drop_index("ix_reports_archived", table_name="reports")
    op.drop_column("reports", "archived_at")
    op.drop_column("reports", "archived")
    op.drop_index("ix_orders_archived", table_name="orders")
    op.drop_column("orders", "archived_at")
    op.drop_column("orders", "archived")
    op.drop_column("orders", "issued_at")
    op.drop_index("ix_patients_archived", table_name="patients")
    op.drop_column("patients", "archived_at")
    op.drop_column("patients", "archived")
