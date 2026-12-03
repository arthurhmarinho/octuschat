"""Estrutura das mensagens e nova tentativa de foto para quem já mandou DM.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-03

`messages.payload` (JSONB anulável). Os contatos sem foto que já mandaram DM
têm `profile_synced_at` zerado: a consulta antiga pode ter sido a do
comentário, recusada por falta de consentimento. Zerado, o perfil é
consultado de novo na próxima vez que a foto for pedida.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0011'
down_revision: Union[str, Sequence[str], None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('messages', sa.Column('payload', postgresql.JSONB(), nullable=True))
    op.execute(
        "UPDATE contacts SET profile_synced_at = NULL "
        "WHERE profile_pic IS NULL AND last_inbound_at IS NOT NULL"
    )


def downgrade() -> None:
    # O UPDATE não é desfeito: só força uma nova consulta de perfil.
    op.drop_column('messages', 'payload')
