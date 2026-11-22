"""Separate PACS connection from viewer; retain historical spreadsheet evidence."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '010_pacs_service_import'
down_revision = '009_service_catalog'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('services', sa.Column('import_metadata', JSONB(), nullable=True))
    op.create_table('pacs_config',
                    sa.Column('id', sa.Integer(), primary_key=True),
                    sa.Column('name', sa.String(100), nullable=False),
                    sa.Column('dicomweb_url', sa.String(500), nullable=False),
                    sa.Column('auth_type', sa.String(10), nullable=False),
                    sa.Column('username', sa.String(200)),
                    sa.Column('encrypted_secret', sa.Text()))


def downgrade():
    op.drop_table('pacs_config')
    op.drop_column('services', 'import_metadata')
