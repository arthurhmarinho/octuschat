"""Pedido público de acesso: `POST /access-requests`.

Chamado só pelo Next (exige `X-Octus-Secret`), sem usuário logado. O Next manda o
IP de quem pediu em `X-Octus-Client-IP`; só o hash dele é guardado, para limitar
abuso. Todo caso de sucesso devolve a mesma resposta, para a rota não revelar
quem já pediu ou já tem conta.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app import crud
from app.core.auth import require_api_secret
from app.core.config import settings
from app.core.database import get_session
from app.core.invite_fields import InvalidField, clean_email, clean_ig_username, clean_name
from app.schemas.access_request import AccessRequestIn
from app.services.access_requests import MAX_PENDING, MAX_PER_IP_PER_HOUR, hash_ip

CLIENT_IP_HEADER = "X-Octus-Client-IP"
MESSAGE_MAX = 500

router = APIRouter(
    prefix="/access-requests", tags=["access-requests"], dependencies=[Depends(require_api_secret)]
)


def _clean(body: AccessRequestIn) -> tuple[str, str, str, str | None]:
    try:
        name = clean_name(body.name)
        if len(name) > 120:
            raise InvalidField("Nome longo demais (até 120 caracteres)")
        email = clean_email(body.email)
        if len(email) > 255:
            raise InvalidField("E-mail inválido")
        ig_username = clean_ig_username(body.ig_username)
        message = (body.message or "").strip() or None
        if message and len(message) > MESSAGE_MAX:
            raise InvalidField(f"Texto longo demais (até {MESSAGE_MAX} caracteres)")
    except InvalidField as exc:
        raise HTTPException(422, str(exc)) from exc
    return name, email, ig_username, message


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_access_request(
    body: AccessRequestIn,
    x_octus_client_ip: str | None = Header(default=None, alias=CLIENT_IP_HEADER),
    db: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    name, email, ig_username, message = _clean(body)
    ok = {"ok": True}

    if await crud.access_request.count_pending(db) >= MAX_PENDING:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Pedidos de acesso temporariamente fechados"
        )

    ip = (x_octus_client_ip or "").strip()[:100]
    ip_hash = hash_ip(ip, settings.api_secret) if ip else None
    if ip_hash:
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        if await crud.access_request.count_recent_by_ip(db, ip_hash, since) >= MAX_PER_IP_PER_HOUR:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "Muitos pedidos. Tente de novo mais tarde"
            )

    if await crud.user.get_by_email(db, email) is not None:
        return ok
    if await crud.access_request.find_open(db, email, ig_username) is not None:
        return ok

    await crud.access_request.create(
        db, name=name, email=email, ig_username=ig_username, message=message, ip_hash=ip_hash
    )
    return ok
