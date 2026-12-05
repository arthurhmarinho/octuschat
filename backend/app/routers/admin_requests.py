"""Administração dos pedidos de acesso e o resumo do `/admin`.

Tudo aqui exige um admin. O link de cadastro (token) só aparece nas respostas de
`approve` e `renew-link`: no banco fica só o hash.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app import crud
from app.core.auth import require_admin
from app.core.config import settings
from app.core.config_check import config_problems, safe_meta_roles_url
from app.core.database import get_session
from app.models.access_request import APPROVED, REJECTED, AccessRequest
from app.models.invite import SIGNUP, UserInvite
from app.models.user import User
from app.schemas.access_request import (
    AccessRequestApproved,
    AccessRequestRead,
    AdminSummary,
    NoteIn,
    RejectIn,
)
from app.schemas.account import AccountRead
from app.services.access_requests import (
    APPROVED_LINK,
    APPROVED_META,
    MAX_PENDING,
    request_stage,
)

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

NOT_FOUND = "Pedido não encontrado"
NOTE_MAX = 500
FILTERS = {"pending", "approved", "rejected", "all"}


async def _accounts_by_owner(db: AsyncSession) -> dict[int, list[AccountRead]]:
    owned: dict[int, list[AccountRead]] = {}
    for account in await crud.account.list_all(db):
        if account.owner_user_id is not None:
            owned.setdefault(account.owner_user_id, []).append(AccountRead.model_validate(account))
    return owned


async def _views(
    db: AsyncSession,
    requests: list[AccessRequest],
    owned: dict[int, list[AccountRead]] | None = None,
) -> list[AccessRequestRead]:
    """`owned` evita consultar as contas de novo quando quem chama já as tem."""
    invites = await crud.invite.get_many(db, [r.invite_id for r in requests if r.invite_id])
    if owned is None:
        owned = await _accounts_by_owner(db)
    views = []
    for r in requests:
        invite = invites.get(r.invite_id) if r.invite_id else None
        user_id = invite.user_id if invite else None
        accounts = owned.get(user_id, []) if user_id else []
        connected = next((a.username for a in accounts if a.username), None)
        views.append(
            AccessRequestRead(
                id=r.id,
                name=r.name,
                email=r.email,
                ig_username=r.ig_username,
                message=r.message,
                status=r.status,
                stage=request_stage(r, invite, accounts),
                created_at=r.created_at,
                decided_at=r.decided_at,
                admin_note=r.admin_note,
                invite_id=invite.id if invite else None,
                invite_expires_at=invite.expires_at if invite else None,
                meta_tester_added=bool(invite and invite.meta_tester_added_at),
                has_account=user_id is not None,
                user_id=user_id,
                instagram_connected=connected,
            )
        )
    return views


async def _view(db: AsyncSession, request: AccessRequest) -> AccessRequestRead:
    return (await _views(db, [request]))[0]


async def _get(db: AsyncSession, request_id: int) -> AccessRequest:
    request = await crud.access_request.get(db, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return request


def _note(value: str | None) -> str | None:
    value = (value or "").strip() or None
    if value and len(value) > NOTE_MAX:
        raise HTTPException(422, f"Nota longa demais (até {NOTE_MAX} caracteres)")
    return value


@router.get("/access-requests", response_model=list[AccessRequestRead])
async def list_requests(
    status_filter: str = Query("all", alias="status"), db: AsyncSession = Depends(get_session)):
    if status_filter not in FILTERS:
        raise HTTPException(422, "Filtro inválido")
    return await _views(db, await crud.access_request.list_for_admin(db, status_filter))


@router.get("/summary", response_model=AdminSummary)
async def summary(db: AsyncSession = Depends(get_session)):
    approved = await crud.access_request.list_for_admin(db, APPROVED)
    owned = await _accounts_by_owner(db)
    stages = [v.stage for v in await _views(db, approved, owned)]
    users = await crud.user.list_all(db)
    pending = await crud.access_request.count_pending(db)
    return AdminSummary(
        pending_requests=pending,
        approved_waiting_meta=stages.count(APPROVED_LINK),
        waiting_signup=stages.count(APPROVED_META),
        users_total=len(users),
        users_without_instagram=sum(1 for u in users if not owned.get(u.id)),
        accounts_needing_reconnect=sum(
            1 for accounts in owned.values() for a in accounts if a.needs_reconnect
        ),
        config_problems=config_problems(settings),
        requests_closed=pending >= MAX_PENDING,
        meta_roles_url=safe_meta_roles_url(settings),
    )


@router.post(
    "/access-requests/{request_id}/approve", response_model=AccessRequestApproved
)
async def approve(
    request_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    request = await _get(db, request_id)
    if request.status == APPROVED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Já aprovado. Use “Gerar novo link”"
        )
    if request.status == REJECTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Pedido recusado. Reabra antes de aprovar")
    if await crud.user.get_by_email(db, request.email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma conta com este e-mail")
    if await crud.invite.find_pending_signup(db, request.ig_username) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Já existe um convite pendente para @{request.ig_username}. Veja em Pessoas",
        )
    # Mesma transação: ou o convite e a aprovação, ou nada.
    invite, token = await crud.invite.create(
        db,
        SIGNUP,
        name=request.name,
        email=request.email,
        ig_username=request.ig_username,
        created_by_user_id=admin.id,
        commit=False,
    )
    await crud.access_request.approve(db, request.id, invite.id, admin.id)
    return AccessRequestApproved(request=await _view(db, request), token=token)


async def _approved_with_invite(db: AsyncSession, request_id: int) -> tuple[AccessRequest, UserInvite | None]:
    request = await _get(db, request_id)
    if request.status != APPROVED:
        raise HTTPException(status.HTTP_409_CONFLICT, "O pedido ainda não foi aprovado")
    invite = await crud.invite.get(db, request.invite_id) if request.invite_id else None
    return request, invite


@router.post(
    "/access-requests/{request_id}/renew-link", response_model=AccessRequestApproved
)
async def renew_link(
    request_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    request, invite = await _approved_with_invite(db, request_id)
    if invite is not None and invite.used_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A pessoa já criou a conta")
    if invite is not None:
        # revoga o anterior (mesmo vencido) e copia nome, e-mail, @ e a marca da Meta
        invite, token = await crud.invite.renew(db, invite)
    else:
        # convite apagado: gera outro a partir do pedido
        if await crud.user.get_by_email(db, request.email) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma conta com este e-mail")
        invite, token = await crud.invite.create(
            db, SIGNUP, name=request.name, email=request.email,
            ig_username=request.ig_username, created_by_user_id=admin.id,
        )
    request = await crud.access_request.set_invite(db, request.id, invite.id)
    return AccessRequestApproved(request=await _view(db, request), token=token)


@router.post("/access-requests/{request_id}/meta-added", response_model=AccessRequestRead)
async def meta_added(request_id: int, db: AsyncSession = Depends(get_session)):
    request, invite = await _approved_with_invite(db, request_id)
    if invite is None or await crud.invite.mark_meta_added(db, invite.id) is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "O convite foi cancelado. Gere um novo link"
        )
    return await _view(db, request)


@router.post("/access-requests/{request_id}/reject", response_model=AccessRequestRead)
async def reject(
    request_id: int,
    body: RejectIn | None = None,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
):
    request = await _get(db, request_id)
    if request.status == APPROVED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Pedido já aprovado")
    note = _note(body.note if body else None)
    request = await crud.access_request.reject(db, request.id, admin.id, note)
    return await _view(db, request)


@router.post("/access-requests/{request_id}/reopen", response_model=AccessRequestRead)
async def reopen(request_id: int, db: AsyncSession = Depends(get_session)):
    request = await _get(db, request_id)
    if request.status != REJECTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só um pedido recusado pode ser reaberto")
    return await _view(db, await crud.access_request.reopen(db, request.id))


@router.patch("/access-requests/{request_id}", response_model=AccessRequestRead)
async def set_note(request_id: int, body: NoteIn, db: AsyncSession = Depends(get_session)):
    await _get(db, request_id)
    request = await crud.access_request.set_note(db, request_id, _note(body.admin_note))
    return await _view(db, request)


@router.delete("/access-requests/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_request(request_id: int, db: AsyncSession = Depends(get_session)):
    """Exclusão definitiva. Um link de cadastro ainda aberto deste pedido é cancelado."""
    request = await _get(db, request_id)
    if request.invite_id:
        await crud.invite.revoke(db, request.invite_id, commit=False)
    await crud.access_request.delete(db, request.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
