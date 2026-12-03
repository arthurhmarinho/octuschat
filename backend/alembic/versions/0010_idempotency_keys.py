"""Chaves de idempotência do tamanho do `mid` da Meta.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-03

- `message_logs.comment_id`: 64 → 255. Nas DMs a chave é o `mid`, que passa de
  100 caracteres; o log estourava depois do envio e a resposta saía repetida.
- `messages.mid` (anulável) com índice único parcial por conta: a mesma DM
  recebida não entra duas vezes no histórico.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        'message_logs', 'comment_id',
        existing_type=sa.String(length=64), type_=sa.String(length=255),
        existing_nullable=False,
    )
    op.add_column('messages', sa.Column('mid', sa.String(length=255), nullable=True))
    op.create_index(
        'uq_messages_account_mid', 'messages', ['account_id', 'mid'],
        unique=True, postgresql_where=sa.text('mid IS NOT NULL'),
    )


def downgrade() -> None:
    op.drop_index('uq_messages_account_mid', table_name='messages')
    op.drop_column('messages', 'mid')
    # Encurta as chaves longas antes de voltar a coluna. Só cortar não serve: os
    # `mid` compartilham um prefixo longo e colidiriam no índice único. O md5 da
    # chave inteira (31 + ':' + 32 = 64) as mantém distintas.
    op.execute(
        "UPDATE message_logs SET comment_id = left(comment_id, 31) || ':' || md5(comment_id) "
        "WHERE length(comment_id) > 64"
    )
    op.alter_column(
        'message_logs', 'comment_id',
        existing_type=sa.String(length=255), type_=sa.String(length=64),
        existing_nullable=False,
    )
