"""Credencial de integración ligada a un usuario

Revision ID: f3a9c1d7b2e4
Revises: e7b1f4a9c205
Create Date: 2026-12-26

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f3a9c1d7b2e4"
down_revision: Union[str, None] = "e7b1f4a9c205"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("integration_tokens", sa.Column("user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_integration_tokens_user_id_users",
        "integration_tokens",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # Las credenciales existentes actúan en nombre de quien las creó.
    op.execute("UPDATE integration_tokens SET user_id = created_by_id")


def downgrade() -> None:
    op.drop_constraint("fk_integration_tokens_user_id_users", "integration_tokens", type_="foreignkey")
    op.drop_column("integration_tokens", "user_id")
