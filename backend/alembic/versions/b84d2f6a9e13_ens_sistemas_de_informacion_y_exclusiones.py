"""ENS: sistemas de información y exclusiones justificadas de medidas

Revision ID: b84d2f6a9e13
Revises: d5a1c8e3f7b2
Create Date: 2026-10-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'b84d2f6a9e13'
down_revision: Union[str, None] = 'd5a1c8e3f7b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    nivel = postgresql.ENUM('low', 'medium', 'high', name='ens_level', create_type=False)
    nivel.create(op.get_bind(), checkfirst=True)

    op.create_table('information_systems',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=50), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('owner', sa.String(length=255), nullable=False),
    sa.Column('confidentiality_level', nivel, nullable=True),
    sa.Column('integrity_level', nivel, nullable=True),
    sa.Column('traceability_level', nivel, nullable=True),
    sa.Column('authenticity_level', nivel, nullable=True),
    sa.Column('availability_level', nivel, nullable=True),
    sa.Column('categorization_justification', sa.Text(), nullable=True),
    sa.Column('categorization_date', sa.Date(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'code', name='uq_information_systems_org_code')
    )
    op.create_index(op.f('ix_information_systems_organization_id'), 'information_systems', ['organization_id'], unique=False)
    op.create_table('ens_measure_exclusions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('system_id', sa.Uuid(), nullable=False),
    sa.Column('measure_code', sa.String(length=20), nullable=False),
    sa.Column('justification', sa.Text(), nullable=False),
    sa.Column('created_by_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['system_id'], ['information_systems.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('system_id', 'measure_code', name='uq_ens_exclusions_system_measure')
    )
    op.create_index(op.f('ix_ens_measure_exclusions_organization_id'), 'ens_measure_exclusions', ['organization_id'], unique=False)
    op.create_index(op.f('ix_ens_measure_exclusions_system_id'), 'ens_measure_exclusions', ['system_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_ens_measure_exclusions_system_id'), table_name='ens_measure_exclusions')
    op.drop_index(op.f('ix_ens_measure_exclusions_organization_id'), table_name='ens_measure_exclusions')
    op.drop_table('ens_measure_exclusions')
    op.drop_index(op.f('ix_information_systems_organization_id'), table_name='information_systems')
    op.drop_table('information_systems')
    postgresql.ENUM(name='ens_level').drop(op.get_bind(), checkfirst=True)
