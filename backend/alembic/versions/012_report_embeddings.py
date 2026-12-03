"""add local semantic search vectors"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "012_report_embeddings"
down_revision = "011_ai_request_metrics"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "report_embeddings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("report_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vector", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("report_id", name="uq_report_embeddings_report_id"),
    )
    op.create_index("ix_report_embeddings_report_id", "report_embeddings", ["report_id"])


def downgrade():
    op.drop_index("ix_report_embeddings_report_id", table_name="report_embeddings")
    op.drop_table("report_embeddings")
