"""Pedidos de acesso (`access_requests`) — só cria tabela, sem tocar em dados.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-01

Formulário público de pedido de acesso, avaliado pelo dono no painel.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'access_requests',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('ig_username', sa.String(length=30), nullable=False),
        sa.Column('message', sa.String(length=500), nullable=True),
        sa.Column('status', sa.String(length=12), server_default='pending', nullable=False),
        sa.Column('invite_id', sa.Integer(), nullable=True),
        sa.Column('decided_by_user_id', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('admin_note', sa.String(length=500), nullable=True),
        sa.Column('ip_hash', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status in ('pending','approved','rejected')", name='ck_access_requests_status'),
        sa.ForeignKeyConstraint(['invite_id'], ['user_invites.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['decided_by_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_access_requests_status', 'access_requests', ['status'], unique=False)
    op.create_index('ix_access_requests_email', 'access_requests', ['email'], unique=False)
    op.create_index('ix_access_requests_ig_username', 'access_requests', ['ig_username'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_access_requests_ig_username', table_name='access_requests')
    op.drop_index('ix_access_requests_email', table_name='access_requests')
    op.drop_index('ix_access_requests_status', table_name='access_requests')
    op.drop_table('access_requests')
