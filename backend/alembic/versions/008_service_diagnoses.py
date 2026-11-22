"""Add editable preliminary-diagnosis lists to services."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "008_service_diagnoses"
down_revision = "007_ai_providers"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("services", sa.Column("diagnosis_codes", postgresql.ARRAY(sa.String(10)), nullable=True))


def downgrade():
    op.drop_column("services", "diagnosis_codes")
