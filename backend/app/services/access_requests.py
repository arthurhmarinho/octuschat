"""Regras dos pedidos de acesso (sem banco)."""

import hashlib
from datetime import datetime, timezone
from typing import Sequence

from app.models.access_request import APPROVED, PENDING, REJECTED, AccessRequest
from app.models.invite import UserInvite

# Estágios mostrados na tela (o status gravado só tem pending/approved/rejected).
PENDING_STAGE = "pending"
REJECTED_STAGE = "rejected"
APPROVED_LINK = "approved_link"
APPROVED_META = "approved_meta"
SIGNED_UP = "signed_up"
ACTIVE = "active"
INVITE_EXPIRED = "invite_expired"

# Com tantos pedidos pendentes, novos pedidos são recusados (503).
MAX_PENDING = 200
# Limite por IP (hash) por hora.
MAX_PER_IP_PER_HOUR = 3


def request_stage(
    request: AccessRequest,
    invite: UserInvite | None,
    user_accounts: Sequence[object] = (),
    now: datetime | None = None,
) -> str:
    """Andamento do pedido: o status gravado + o convite ligado + as contas do usuário.

    `user_accounts`: contas do Instagram do usuário que usou o convite.
    """
    if request.status == PENDING:
        return PENDING_STAGE
    if request.status == REJECTED:
        return REJECTED_STAGE
    if request.status != APPROVED:
        raise ValueError(f"status desconhecido: {request.status}")
    # Convite apagado (FK SET NULL): só dá para gerar outro.
    if invite is None:
        return INVITE_EXPIRED
    if invite.used_at is not None:
        return ACTIVE if user_accounts else SIGNED_UP
    now = now or datetime.now(timezone.utc)
    if invite.revoked_at is not None or invite.expires_at <= now:
        return INVITE_EXPIRED
    return APPROVED_META if invite.meta_tester_added_at is not None else APPROVED_LINK


def hash_ip(ip: str, secret: str) -> str:
    """sha256(ip + segredo): o IP em si nunca é gravado."""
    return hashlib.sha256(f"{ip}{secret}".encode("utf-8")).hexdigest()
