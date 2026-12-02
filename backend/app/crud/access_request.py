"""Operações de banco para pedidos de acesso (`access_requests`)."""

from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.access_request import APPROVED, PENDING, REJECTED, AccessRequest


async def create(
    db: AsyncSession,
    *,
    name: str,
    email: str,
    ig_username: str,
    message: str | None = None,
    ip_hash: str | None = None,
) -> AccessRequest:
    request = AccessRequest(
        name=name,
        email=email.strip().lower(),
        ig_username=ig_username,
        message=message,
        ip_hash=ip_hash,
        status=PENDING,
    )
    db.add(request)
    await db.commit()
    await db.refresh(request)
    return request


async def get(db: AsyncSession, request_id: int) -> AccessRequest | None:
    return await db.get(AccessRequest, request_id, populate_existing=True)


async def find_open(db: AsyncSession, email: str, ig_username: str) -> AccessRequest | None:
    """Pedido pendente ou aprovado com o mesmo e-mail OU o mesmo @."""
    result = await db.execute(
        select(AccessRequest)
        .where(
            AccessRequest.status.in_((PENDING, APPROVED)),
            or_(
                AccessRequest.email == email.strip().lower(),
                AccessRequest.ig_username == ig_username,
            ),
        )
        .order_by(AccessRequest.id)
        .limit(1)
    )
    return result.scalars().first()


async def count_recent_by_ip(db: AsyncSession, ip_hash: str, since: datetime) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(AccessRequest)
        .where(AccessRequest.ip_hash == ip_hash, AccessRequest.created_at >= since)
    )
    return result.scalar_one()


async def count_pending(db: AsyncSession) -> int:
    result = await db.execute(
        select(func.count()).select_from(AccessRequest).where(AccessRequest.status == PENDING)
    )
    return result.scalar_one()


async def list_for_admin(
    db: AsyncSession, status_filter: str | None = None
) -> list[AccessRequest]:
    """Do mais novo ao mais velho. `status_filter` vazio ou "all" traz tudo."""
    stmt = select(AccessRequest).order_by(AccessRequest.created_at.desc(), AccessRequest.id.desc())
    if status_filter and status_filter != "all":
        stmt = stmt.where(AccessRequest.status == status_filter)
    return list((await db.execute(stmt)).scalars().all())


async def approve(
    db: AsyncSession, request_id: int, invite_id: int, admin_id: int, *, commit: bool = True
) -> AccessRequest | None:
    request = await get(db, request_id)
    if request is None:
        return None
    request.status = APPROVED
    request.invite_id = invite_id
    request.decided_by_user_id = admin_id
    request.decided_at = datetime.now(timezone.utc)
    if commit:
        await db.commit()
    else:
        await db.flush()
    return request


async def set_invite(db: AsyncSession, request_id: int, invite_id: int) -> AccessRequest | None:
    """Troca o convite ligado (link novo)."""
    request = await get(db, request_id)
    if request is None:
        return None
    request.invite_id = invite_id
    await db.commit()
    return request


async def reject(
    db: AsyncSession, request_id: int, admin_id: int, note: str | None = None
) -> AccessRequest | None:
    request = await get(db, request_id)
    if request is None:
        return None
    request.status = REJECTED
    request.decided_by_user_id = admin_id
    request.decided_at = datetime.now(timezone.utc)
    if note is not None:
        request.admin_note = note
    await db.commit()
    return request


async def reopen(db: AsyncSession, request_id: int) -> AccessRequest | None:
    """Volta um recusado para pendente. Outro status fica como está."""
    request = await get(db, request_id)
    if request is None:
        return None
    if request.status == REJECTED:
        request.status = PENDING
        request.decided_by_user_id = None
        request.decided_at = None
        await db.commit()
    return request


async def set_note(db: AsyncSession, request_id: int, note: str | None) -> AccessRequest | None:
    request = await get(db, request_id)
    if request is None:
        return None
    request.admin_note = note
    await db.commit()
    return request


async def delete(db: AsyncSession, request_id: int) -> bool:
    """Exclusão definitiva (pedido de remoção de dados)."""
    request = await get(db, request_id)
    if request is None:
        return False
    await db.delete(request)
    await db.commit()
    return True
