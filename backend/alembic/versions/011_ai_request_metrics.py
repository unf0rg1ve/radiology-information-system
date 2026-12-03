"""Store operational AI latency and error metrics."""
from alembic import op
import sqlalchemy as sa

revision = "011_ai_request_metrics"
down_revision = "010_pacs_service_import"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("ai_request_logs", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.add_column("ai_request_logs", sa.Column("error_code", sa.String(80), nullable=True))

def downgrade():
    op.drop_column("ai_request_logs", "error_code")
    op.drop_column("ai_request_logs", "duration_ms")
