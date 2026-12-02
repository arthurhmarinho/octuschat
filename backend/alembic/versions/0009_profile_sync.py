"""Sincronização de @ e foto — só acrescenta colunas anuláveis.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01

`instagram_accounts.profile_picture_url` / `profile_synced_at` e
`contacts.profile_synced_at`.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('instagram_accounts', sa.Column('profile_picture_url', sa.Text(), nullable=True))
    op.add_column('instagram_accounts', sa.Column('profile_synced_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('contacts', sa.Column('profile_synced_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('contacts', 'profile_synced_at')
    op.drop_column('instagram_accounts', 'profile_synced_at')
    op.drop_column('instagram_accounts', 'profile_picture_url')
