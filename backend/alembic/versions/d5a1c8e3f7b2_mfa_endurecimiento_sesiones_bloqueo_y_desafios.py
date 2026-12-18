"""MFA: endurecimiento (versión de sesión, bloqueo persistente, desafíos de un solo uso, códigos de recuperación con bcrypt)

Revision ID: d5a1c8e3f7b2
Revises: 3c7e9a1b5d42
Create Date: 2026-12-17 12:00:00.000000

Los códigos de recuperación anteriores se guardaban con SHA-256 y 49 bits de
entropía: no son convertibles al nuevo formato (identificador público más bcrypt
sobre 88 bits), así que esta migración los elimina. Los usuarios que ya tengan
el MFA activado conservan su secreto TOTP y deben generar un juego nuevo desde
Seguridad de la cuenta.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd5a1c8e3f7b2'
down_revision: Union[str, None] = '3c7e9a1b5d42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('token_version', sa.Integer(), server_default='0', nullable=False))
    op.add_column('users', sa.Column('mfa_failed_attempts', sa.Integer(), server_default='0', nullable=False))
    op.add_column('users', sa.Column('mfa_locked_until', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('password_changed_at', sa.DateTime(timezone=True), nullable=True))

    op.execute("DELETE FROM mfa_recovery_codes")
    op.drop_index(op.f('ix_mfa_recovery_codes_code_hash'), table_name='mfa_recovery_codes')
    op.alter_column('mfa_recovery_codes', 'code_hash',
               existing_type=sa.String(length=64),
               type_=sa.String(length=72),
               existing_nullable=False)
    op.add_column('mfa_recovery_codes', sa.Column('code_id', sa.String(length=8), nullable=False))
    op.create_index(op.f('ix_mfa_recovery_codes_code_id'), 'mfa_recovery_codes', ['code_id'], unique=False)

    op.create_table('mfa_challenges',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('purpose', sa.String(length=20), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_mfa_challenges_user_id'), 'mfa_challenges', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_mfa_challenges_user_id'), table_name='mfa_challenges')
    op.drop_table('mfa_challenges')

    op.execute("DELETE FROM mfa_recovery_codes")
    op.drop_index(op.f('ix_mfa_recovery_codes_code_id'), table_name='mfa_recovery_codes')
    op.drop_column('mfa_recovery_codes', 'code_id')
    op.alter_column('mfa_recovery_codes', 'code_hash',
               existing_type=sa.String(length=72),
               type_=sa.String(length=64),
               existing_nullable=False)
    op.create_index(op.f('ix_mfa_recovery_codes_code_hash'), 'mfa_recovery_codes', ['code_hash'], unique=False)

    op.drop_column('users', 'password_changed_at')
    op.drop_column('users', 'mfa_locked_until')
    op.drop_column('users', 'mfa_failed_attempts')
    op.drop_column('users', 'token_version')
