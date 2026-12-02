"""Pedido de acesso feito pelo formulário público (`/solicitar-acesso`).

O status gravado diz só pendente, aprovado ou recusado. O andamento depois da
aprovação (link, Meta, cadastro, Instagram) é calculado em
`services.access_requests.request_stage`, a partir do convite ligado.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"


class AccessRequest(Base):
    __tablename__ = "access_requests"
    __table_args__ = (
        CheckConstraint(
            "status in ('pending','approved','rejected')", name="ck_access_requests_status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Minúsculo.
    email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    # Sem "@", minúsculo.
    ig_username: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    # "Como pretende usar?"
    message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(12), index=True, nullable=False, default=PENDING, server_default=PENDING
    )
    invite_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("user_invites.id", ondelete="SET NULL"), nullable=True
    )
    decided_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Nota interna do dono: nunca é mostrada a quem pediu.
    admin_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # sha256(ip + api_secret): só para limitar abuso, o IP não é guardado.
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
