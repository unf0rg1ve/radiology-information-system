"""Keep researched tariffs separate from approved amounts and preserve legacy links."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "009_service_catalog"
down_revision = "008_service_diagnoses"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("services", sa.Column("catalog_key", sa.String(100), nullable=True))
    op.create_unique_constraint("uq_services_catalog_key", "services", ["catalog_key"])
    op.add_column("services", sa.Column("legacy_service_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_services_legacy", "services", "services", ["legacy_service_id"], ["id"])
    op.add_column("services", sa.Column("tariff_reference", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("services", "tariff_reference")
    op.drop_constraint("fk_services_legacy", "services", type_="foreignkey")
    op.drop_column("services", "legacy_service_id")
    op.drop_constraint("uq_services_catalog_key", "services", type_="unique")
    op.drop_column("services", "catalog_key")
