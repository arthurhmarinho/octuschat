"""Lista de contatos (pessoas com quem a conta interagiu)."""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import crud
from app.core.auth import current_user
from app.core.database import get_session
from app.core.ownership import owned_account
from app.models.user import User
from app.services import automation_engine, avatar, token_service

router = APIRouter(prefix="/contacts", tags=["contacts"])


@router.get("")
async def list_contacts(
    account_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    await owned_account(account_id, user, db)
    contacts = await crud.contact.list_by_account(db, account_id)
    return [
        {
            "id": c.id,
            "ig_user_id": c.ig_user_id,
            "username": c.username,
            "has_avatar": bool(c.profile_pic),
            "avatar_pending": c.avatar_pending,
            "profile_synced_at": c.profile_synced_at,
            "first_seen": c.first_seen,
            "last_message_at": c.last_message_at,
        }
        for c in contacts
    ]


@router.get("/{contact_id}/avatar")
async def contact_avatar(
    contact_id: int,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """Foto do contato, servida pelo backend (a URL da Meta expira em dias).

    404 para contato de outra conta/usuário. Sem imagem, 404: o front mostra
    a inicial.
    """
    contact = await crud.contact.get(db, contact_id)
    if contact is None:
        raise HTTPException(404, "Contato não encontrado")
    # Mesmo 404 para contato de outro usuário (não revela que existe).
    try:
        account = await owned_account(contact.account_id, user, db)
    except HTTPException:
        raise HTTPException(404, "Contato não encontrado")

    url, synced = contact.profile_pic, contact.profile_synced_at
    # Devolve a conexão ao pool antes de ir à rede: uma lista pede dezenas de
    # fotos, e cada download segurava uma das poucas conexões por até 5 s.
    # (`commit`, não `rollback`: os objetos continuam carregados.)
    await db.commit()

    img = await avatar.fetch_image(url)
    if img.data is None and (img.expired or not url):
        if synced is None or avatar.older_than_resync(synced):
            try:
                token = token_service.read_token(account)
                await automation_engine._enrich_contact(db, account, contact, token, force=True)
            except Exception:  # noqa: BLE001
                pass
            img = await avatar.fetch_image(contact.profile_pic)
    if img.data is None:
        return Response(status_code=404, headers={"Cache-Control": "private, max-age=300"})
    return Response(
        content=img.data,
        media_type=img.content_type,
        headers={"Cache-Control": "private, max-age=86400"},
    )
