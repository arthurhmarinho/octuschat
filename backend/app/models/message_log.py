"""Registro de mensagens disparadas — auditoria e idempotência.

Evita responder o mesmo comentário ou DM duas vezes (a Meta pode reenviar o
webhook e o worker tenta de novo) e dá histórico para o dashboard.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

PROCESSING = "processing"  # chave reservada, envio em andamento (ou interrompido)
SENT = "sent"
FAILED = "failed"
SKIPPED = "skipped"


class MessageLog(Base):
    __tablename__ = "message_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    automation_id: Mapped[int | None] = mapped_column(
        ForeignKey("automations.id", ondelete="SET NULL"), nullable=True
    )
    # Chave de idempotência, única: id do comentário ou `mid` da DM (o `mid` da
    # Meta passa de 100 caracteres).
    comment_id: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    recipient_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # PROCESSING | SENT | FAILED | SKIPPED
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
