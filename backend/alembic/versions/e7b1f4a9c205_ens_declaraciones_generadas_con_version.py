"""ENS: constancia de las Declaraciones de Aplicabilidad generadas, con la versión del catálogo

Revision ID: e7b1f4a9c205
Revises: b84d2f6a9e13
Create Date: 2026-12-26 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e7b1f4a9c205'
down_revision: Union[str, None] = 'b84d2f6a9e13'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('ens_applicability_statements',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('system_id', sa.Uuid(), nullable=True),
    sa.Column('system_code', sa.String(length=50), nullable=False),
    sa.Column('generated_by_id', sa.Uuid(), nullable=True),
    sa.Column('generated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('format', sa.String(length=10), nullable=False),
    sa.Column('category', sa.String(length=10), nullable=False),
    sa.Column('levels', sa.JSON(), nullable=False),
    sa.Column('catalog_version', sa.String(length=20), nullable=False),
    sa.Column('catalog_xml_sha256', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['generated_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['system_id'], ['information_systems.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ens_applicability_statements_organization_id'), 'ens_applicability_statements', ['organization_id'], unique=False)
    op.create_index(op.f('ix_ens_applicability_statements_system_id'), 'ens_applicability_statements', ['system_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_ens_applicability_statements_system_id'), table_name='ens_applicability_statements')
    op.drop_index(op.f('ix_ens_applicability_statements_organization_id'), table_name='ens_applicability_statements')
    op.drop_table('ens_applicability_statements')
