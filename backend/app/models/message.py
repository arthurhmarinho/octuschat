"""Mensagem trocada com um contato (histórico de conversa)."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        # A mesma DM recebida não entra duas vezes (o worker pode tentar de novo).
        Index(
            "uq_messages_account_mid", "account_id", "mid",
            unique=True, postgresql_where=text("mid IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    contact_id: Mapped[int] = mapped_column(
        ForeignKey("contacts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # "out" = enviada pela conta | "in" = recebida do contato
    direction: Mapped[str] = mapped_column(String(3), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # `mid` da Meta, só nas recebidas por DM.
    mid: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Estrutura da mensagem como o Instagram a mostra (botões, respostas
    # rápidas, imagem, fallback). Nulo nas recebidas e nas gravadas antes da
    # migração 0011; `text` continua sendo a versão legível.
    payload: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    # comment_reply | dm | broadcast
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
